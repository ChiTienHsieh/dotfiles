"""Mix the new instrumental with approved room audio and move cues."""
import math
import subprocess as sp
from array import array

RATE = 48000


def effects(plan, seconds, path):
    samples = array("f", [0]) * round(seconds * RATE)
    scale = [62, 64, 66, 69, 71, 74, 76]

    def note(at, midi, decay):
        offset = round(at * RATE)
        step = math.tau * 440 * 2**((midi - 69)/12) / RATE
        for i in range(min(round(decay*RATE*6), len(samples)-offset)):
            t = i/RATE
            env = .14 * (1-math.exp(-900*t)) * math.exp(-t/decay)
            samples[offset+i] += env * (math.sin(step*i) + .19*math.sin(2*step*i))

    for i, move in enumerate(plan["moves"]):
        note(move[0], scale[i % len(scale)], .085)
    if "finish" in plan:
        for i, pitch in enumerate((62, 69, 74, 78, 81)):
            note(plan["finish"]+.08*i, pitch, .23)
    with path.open("wb") as f:
        samples.tofile(f)


def mix_audio(source, score, target, plan, seconds, offset):
    duration = float(sp.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", str(score.resolve())]))
    if abs(duration - seconds) > .1:
        raise ValueError("Compose the score to the full clip length (within 100 ms)")
    fx = target.with_suffix(".f32")
    effects(plan, seconds, fx)
    inputs = ["-i", str(source.resolve()), "-i", str(score.resolve()),
              "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", str(fx)]
    voices = [(a, b) for a, b, *_ in plan.get("speech", [])]
    voices.extend((s["chunks"][0][0], s["end"]) for s in plan.get("seven", []))
    speech = "+".join(f"between(t,{a},{b})" for a, b in voices) or "0"
    # A decoded audio frame can outlast the start of a short shout.
    chain = [f"[1:a:0]asetpts=PTS-STARTPTS,aeval='val(ch)*if({speech},0.34,1)':c=same[score]"]
    streams = "[score][2:a]"
    if offset is not None:
        samples = round(offset * RATE)
        sync = (f"adelay={samples}S:all=1" if samples >= 0
                else f"atrim=start_sample={-samples}")
        # Sample-wise edits keep even short redactions independent of packet size.
        mute = "+".join(f"between(t,{a},{b})" for a,b in plan.get("mute", [])) or "0"
        chain.append(f"[0:a:0]aresample={RATE},{sync},asetpts=N/SR/TB,aformat=channel_layouts=stereo,"
                     f"aeval='if({mute},0,val(ch))':c=stereo[room]")
        streams += "[room]"
    chain.append(f"{streams}amix=inputs={3 if offset is not None else 2}:normalize=0,"
                 "alimiter=limit=0.79:level=0:latency=1[out]")
    sp.run(["ffmpeg", "-v", "error", "-n", *inputs, "-filter_complex", ";".join(chain),
            "-map", "[out]", "-t", str(seconds), "-ar", str(RATE), "-ac", "2",
            "-c:a", "aac", "-b:a", "256k", str(target)], check=True)
