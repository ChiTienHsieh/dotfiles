# Dotfiles

[![CI](https://github.com/ChiTienHsieh/dotfiles/actions/workflows/ci.yml/badge.svg)](https://github.com/ChiTienHsieh/dotfiles/actions/workflows/ci.yml)

[English](README.md) | 繁體中文

macOS／Unix 用的個人 dotfiles，用符號連結 (symlink) 管理。除了一般的 shell、git、tmux、編輯器設定，這個 repo 也放了我用的 coding agent（Claude Code、Codex CLI、Grok）的指示檔與 skills。

## 快速開始

需要 Python 3.11 以上，且 `python3` 在 `PATH` 上。

```bash
git clone --recursive https://github.com/ChiTienHsieh/dotfiles.git ~/dotfiles
cd ~/dotfiles
./install.sh
source ~/.bash_profile
```

`install.sh` 把 `~` 下的每個檔案連結到這個 repo。會被覆蓋的檔案先備份到 `~/.dotfiles_backup/<時間戳>/`，想還原（解除安裝）就把備份複製回去。

## 內容

```
dotfiles/
├── bash/ zsh/ vim/ tmux/ ghostty/ zed/   # shell、編輯器、終端機設定
├── git/                             # .gitconfig、全域 ignore、pre-commit hooks
├── gh/                              # GitHub CLI 設定
├── bun/ npm/ pnpm/                  # 套件管理器的防護設定（seed，只複製一次）
├── nvim/                            # Neovim 設定（git submodule）
├── agents/                          # 所有 agent 共用的 AGENTS.md 與 notes
├── claude/                          # Claude Code：CLAUDE.md、settings、hooks、agents
├── codex/                           # Codex CLI：config 種子與可攜設定、hooks、sandbox 設定
├── grok/                            # Grok：sandbox 設定
├── skills/                          # shared/、claude/、codex/ 三類 skills
├── hooks/                           # pre-commit hook 用的英文詞彙 allowlist
├── macos/                           # macOS defaults（鍵盤快捷鍵），手動執行
├── scripts/                         # sync-skills.sh 與安裝輔助腳本
├── userscripts/                     # 瀏覽器 userscript（Tampermonkey）
├── templates/                       # secrets 與本機專用檔的範本
├── tests/                           # 安裝與 hook 測試（CI 會跑）
└── install.sh
```

## Agent 怎麼載入規則

所有 agent 共用一份規則檔，各 runtime 用自己支援的方式拿到它：

```text
~/.claude/CLAUDE.md -> claude/CLAUDE.md                 # 用 @ 引入 agents/AGENTS.md
~/.codex/AGENTS.md  =  agents/AGENTS.md + codex/AGENTS.md  # install.sh 串接產生
```

改 repo 裡的檔案，再跑一次 `./install.sh`。`~/.codex` 只連結受管理的檔案，既有的 `config.toml` 還是一般檔案，由 Codex runtime 自己管。裝了 Codex CLI 的話，installer 會走 Codex 的 config RPC（一次寫完，不會寫一半），只同步 `codex/config.portable.toml` 列出的設定；其他設定和 session 資料都不動。

`skills/shared/` 同時裝進 Claude Code 與 Codex；`skills/claude/`、`skills/codex/` 只裝各自的 runtime。只想重新同步 skills：

```bash
./scripts/sync-skills.sh
```

## 只在本機的檔案

從範本建立，永不 commit：

- `~/.secrets/index.sh`：API key 與 token，shell 啟動時 source
- `~/.aliases.local`：本機專用 alias
- `~/.gitconfig.local`：credential helper 與只有這台機器要的 git 設定
- `~/.codex/config.toml`：由 runtime 自己管；dotfiles 只管 `config.portable.toml` 裡列出的那幾個鍵

互動式 zsh 要自動載入哪些服務，在 `~/.secrets/index.sh` 指定，不用改 `.zshrc`：

```sh
DOTFILES_ZSH_PROVIDERS="claude-code"  # 設成 "" 就不自動讀取任何服務的獨立檔案
```

清單只認得 [zsh/secrets/index.sh](zsh/secrets/index.sh) 明列的服務，目前只有 `claude-code`。
名稱用空格分隔，未知名稱會略過。沒設清單或沒有本機 `index.sh` 時，預設仍啟用 `claude-code`。

只有在環境和本機 `index.sh` 都沒提供非空的 `CLAUDE_CODE_OAUTH_TOKEN` 時，
才會讀取 `~/.secrets/claude-code-oauth-token.sh`。
檔案只放一行 `export CLAUDE_CODE_OAUTH_TOKEN="…"`。值限英數字和 `._~+/=-`，
可用單引號、雙引號或不加引號。可以有空行和註解；有其他指令或重複設定就整份略過。
目錄和檔案都要由自己擁有、不是符號連結，且不允許其他人寫入（建議分別用 `700`、`600`）。
zsh 不會自動執行其他腳本。`ANTHROPIC_API_KEY` 仍只在需要的專案設定。

## 更新

```bash
cd ~/dotfiles
git pull
git submodule update --recursive
./install.sh
```
