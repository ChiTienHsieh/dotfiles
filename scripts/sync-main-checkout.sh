#!/usr/bin/env bash
# 讓主 checkout（使用者正在用的 ~/dotfiles）跟上 origin/main，不弄丟任何東西。
# 從 worktree 跑也一樣，動的是主 checkout。exit 1 是停下來：照印出來的原因回報使用者。
set -euo pipefail
# 檔名照字面比對，不當成 glob
export GIT_LITERAL_PATHSPECS=1

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)")"

stop() {
    printf '停下來：%s\n' "$1" >&2
    exit 1
}

git fetch --quiet origin main
# 之後都用這一個 commit：中途 origin/main 又更新，也不會比對一份、合併另一份
target="$(git rev-parse origin/main)"

branch="$(git symbolic-ref --quiet --short HEAD || true)"
if [ "$branch" != main ]; then
    where="${branch:-detached HEAD}"
    [ -n "$(git branch -r --contains HEAD)" ] || stop "主 checkout 在 ${where}，HEAD 還沒 push"
    git switch --quiet main || stop "Git 拒絕切回 main（原因在上面：dirty 檔衝突，或 main 在別的 worktree）"
    printf '從 %s 切回 main；那邊還沒合併的改動暫時不生效\n' "$where"
fi
git merge-base --is-ancestor HEAD "$target" || stop "main 有還沒 push 的 commit，不能直接快轉到 origin/main"

# 使用者從 app 改的檔，收進 main 的 PR 合併後，內容已經跟 origin/main 一樣，Git 卻還是會擋合併：還原它們。
# 只動沒有 stage 的檔：index 裡另有一份不同的內容時不碰，讓合併擋下來
restored=()
while IFS= read -r -d '' f; do
    if git diff --cached --quiet -- "$f" && git diff --quiet "$target" -- "$f"; then
        git restore --worktree -- "$f"
        restored+=("$f")
        printf '%s 已經跟 origin/main 一樣，還原後再合併\n' "$f"
    fi
done < <(git diff -z --name-only)

# 用 merge --ff-only 而不是 pull：不會再 fetch 一次，也不受 ~/.gitconfig 的 pull.rebase=true 影響（rebase 模式只要有 dirty 檔就整個拒絕）
if ! git merge --quiet --ff-only "$target"; then
    # 剛才還原的檔放回比對時那一版（內容和執行權限），使用中的設定不會退回舊版
    for f in ${restored[@]+"${restored[@]}"}; do
        if git cat-file -e "$target:$f" 2>/dev/null; then
            git restore --source="$target" --worktree -- "$f"
        else
            rm -f -- "$f"
        fi
    done
    stop "合併被擋（原因在上面：dirty 檔跟新的 main 衝突）"
fi
printf '主 checkout 已經跟上 origin/main（%s）\n' "$(git rev-parse --short "$target")"
