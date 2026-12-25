"""Local campaign workspace. Python 3.10+, FFmpeg + ffprobe. No network calls."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def write(path, data):
    if not isinstance(data, str):
        data = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data, encoding="utf8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True)


def ff(*args, cwd=None):
    run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", *args, cwd=cwd)


def init(root, demo):
    root.mkdir(parents=True, exist_ok=False)
    (root / "assets").mkdir()
    p = dict(product="", audience="", market="", placement="", objective="",
             promise="", evidence="", objection="", brand_lock="", cta="", copy="",
             category="unknown", width=1080, height=1920, fps=30, mix="",
             test="", shots=[], demo=demo)
    for i, role in enumerate(["hook", "proof", "action"], 1):
        p["shots"].append(dict(id=f"s{i}", role=role, frames=90, source=f"s{i}.mp4",
                               caption="", direction="", continuity="", rights="", trim=0))
    if demo:
        p.update(product="دفتر يومي افتراضي", audience="طالب يخطط ليومه", market="تجريبي",
                 placement="عمودي", objective="معاينة صفحة", promise="ثلاث خانات للأولويات",
                 evidence="نموذج الصفحة", objection="ازدحام المهام", brand_lock="ورق عاجي وحبر أزرق",
                 cta="شاهد نموذج الصفحة", copy="رتّب أولويات يومك", width=360, height=640,
                 test="جرّب سؤالاً مقابل عرض الصفحة أولاً", category="general")
        for s, title, action, color in zip(p["shots"],
                ["من أين تبدأ؟", "ثلاث أولويات لليوم", p["cta"]],
                ["قائمة مزدحمة", "تظهر ثلاث خانات", "تثبيت الغلاف"],
                ["162642", "235362", "343051"]):
            s.update(caption=title, direction=action, continuity="دفتر ثابت من الأعلى",
                     rights="synthetic test", frames=60)
            ff("-f", "lavfi", "-i", f"color=c=0x{color}:s=360x640:r=30:d=2",
               "-c:v", "libx264", root / "assets" / s["source"])
    write(root / "plan.json", p)
    write(root / "session.md", "# سجل الحملة\n\nالقرار | الدليل | المنجز | العائق | الخطوة التالية\n")
    write(root / "review.json", dict(build="", reviewer="", rights="", claims="",
          visual_audio="", destination="", platform="", regulatory="", decision="pending"))


def asset(root, name):
    require(isinstance(name, str) and re.fullmatch(r"[\w.-]+", name)
            and name not in (".", ".."), f"Invalid asset name {name}")
    file = root / "assets" / name
    require(not file.is_symlink() and file.resolve().parent == root / "assets", "Unsafe path")
    return file


def validate(p):
    for k in ["width", "height", "fps"]:
        require(type(p[k]) is int and p[k] > 0, k)
    require(p["width"] % 2 == p["height"] % 2 == 0 and p["fps"] <= 120, "Even dimensions, fps <=120")
    require(p["shots"] and type(p["demo"]) is bool, "Empty edit or invalid demo flag")
    seen = set()
    for s in p["shots"]:
        require(re.fullmatch("[a-zA-Z0-9_-]+", s["id"]) and s["id"] not in seen, "Shot ID")
        seen.add(s["id"])
        require(type(s["frames"]) is int and s["frames"] > 0 and s["trim"] >= 0, "Timing")
        require(not any(c in s["caption"] for c in "{}\\\n\r"), "Plain single-line captions only")


def stamp(frame, fps):
    t = round(frame * 1000 / fps)
    return f"{t//3600000:02}:{t//60000%60:02}:{t//1000%60:02},{t%1000:03}"


def prepare(root, p):
    blocks, subs, pos, missing = [], [], 0, []
    for i, s in enumerate(p["shots"], 1):
        end = pos + s["frames"]
        span = stamp(pos, p["fps"]) + " --> " + stamp(end, p["fps"])
        if s["caption"]:
            subs.append(f'{len(subs)+1}\n{span}\n{s["caption"]}\n\n')
        blocks.append(f"""## {s['id']} · {s['role']} · {span}
المنتج {p['product']}، الجمهور {p['audience']}، الفائدة {p['promise']}
مرجع الهوية الثابت {p['brand_lock']}
نفّذ {s['direction']}
الاستمرارية {s['continuity']}
الإطار {p['width']}×{p['height']}، المدة {s['frames']/p['fps']:.3f} ثانية بعد القص.
حافظ على حقيقة المنتج وهندسته والشعار. لا تضف كتابة أو ادعاءات. اترك حيزاً للنص في المونتاج.
الملف المطلوب {s['source']}، نص المونتاج «{s['caption']}».
""")
        pos = end
        if not asset(root, s["source"]).is_file():
            missing.append(s["source"])
    if p["mix"] and not asset(root, p["mix"]).is_file():
        missing.append(p["mix"])
    write(root / "prompts.md", "\n".join(blocks))
    write(root / "captions.srt", "".join(subs))
    return missing, pos


def fingerprint(root, p):
    names = [s["source"] for s in p["shots"]] + ([p["mix"]] if p["mix"] else [])
    return [digest(root / "plan.json"), digest(Path(__file__)),
            *[digest(asset(root, n)) for n in names]]


def probe(path):
    return json.loads(run("ffprobe", "-v", "error", "-count_frames", "-show_streams",
                          "-show_format", "-of", "json", path))


def render(root, p, frames, tmp):
    before = fingerprint(root, p)
    w, h, fps = p["width"], p["height"], p["fps"]
    duration = frames / fps
    parts = []
    for i, s in enumerate(p["shots"]):
        src = asset(root, s["source"])
        still = src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        args = ["-loop", "1", "-framerate", str(fps)] if still else ["-ss", str(s["trim"])]
        filt = (f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p")
        part = tmp / f"{i}.mp4"
        ff(*args, "-i", src, "-an", "-vf", filt, "-frames:v", str(s["frames"]),
           "-c:v", "libx264", "-crf", "15", part)
        require(int(probe(part)["streams"][0]["nb_read_frames"]) == s["frames"],
                "Short source " + s["id"])
        parts.append(f"file {i}.mp4\n")
    write(tmp / "list.txt", "".join(parts))
    shutil.copy(root / "captions.srt", tmp / "captions.srt")
    args = ["-f", "concat", "-safe", "1", "-i", "list.txt"]
    if p["mix"]:
        audio = asset(root, p["mix"])
        require(abs(float(probe(audio)["format"]["duration"]) - duration) <= .15, "Check mix length")
        args += ["-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
    if (tmp / "captions.srt").stat().st_size:
        args += ["-vf", "subtitles=captions.srt:force_style='FontName=DejaVu Sans,FontSize=13,MarginV=54,Outline=1'"]
    out = tmp / "master.mp4"
    ff(*args, "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(fps),
       "-t", str(duration), "-movflags", "+faststart", out, cwd=tmp)
    info = probe(out)
    v = info["streams"][0]
    require((v["width"], v["height"], int(v["nb_read_frames"])) == (w, h, frames), "Frame mismatch")
    require(abs(float(info["format"]["duration"]) - duration) < .16, "Duration mismatch")
    require(any(t["codec_type"] == "audio" for t in info["streams"]) == bool(p["mix"]), "Audio mismatch")
    ff("-i", out, "-f", "null", "-")
    require(before == fingerprint(root, p), "Inputs changed during render")
    out.replace(root / out.name)
    write(root / "build.json", dict(inputs=before, sha256=digest(root / out.name),
          seconds=duration, frames=frames, audio=bool(p["mix"]), size=[w, h]))


def review_id(b):
    return hashlib.sha256("".join([*b["inputs"], b["sha256"]]).encode()).hexdigest()


def current(root, p):
    b = read(root / "build.json")
    require(b["inputs"] == fingerprint(root, p) and b["sha256"] == digest(root / "master.mp4"),
            "Stale build. Render and review again.")
    return b


def package(root, p):
    require(not p["demo"], "Demo cannot ship")
    b = current(root, p)
    r = read(root / "review.json")
    require(r["build"] == review_id(b) and r["decision"] == "approved", "Unreviewed master")
    require(p["category"] in ("general", "regulated"), "Classify product")
    fields = ["reviewer", "rights", "claims", "visual_audio", "destination", "platform"]
    if p["category"] == "regulated":
        fields.append("regulatory")
    require(all(r[k].strip() for k in fields), "Missing review evidence")
    dest = root / ("release-" + review_id(b)[:12])
    dest.mkdir()
    for name in ["master.mp4", "captions.srt"]:
        shutil.copy(root / name, dest / name)
    write(dest / "post.txt", p["copy"])
    print(dest)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("command", choices=["init", "demo", "status", "render", "package"])
    a.add_argument("folder", type=Path)
    opts = a.parse_args()
    root = opts.folder.resolve()
    if opts.command in ("init", "demo"):
        init(root, opts.command == "demo")
    p = read(root / "plan.json")
    validate(p)
    missing, frames = prepare(root, p)
    gaps = [k for k, v in p.items() if isinstance(v, str) and not v.strip() and k != "mix"]
    gaps += [s["id"] + "." + k for s in p["shots"]
             for k in ["direction", "continuity", "rights", "role"] if not s[k].strip()]
    print("Missing assets", missing, "Brief gaps", gaps, "Frames", frames)
    if opts.command in ("render", "demo"):
        require(not missing, "Supply missing sources")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            render(root, p, frames, Path(tmp))
    if opts.command == "package":
        require(not gaps and not missing, "Incomplete campaign")
        package(root, p)
    elif not missing and (root / "build.json").exists():
        print("Review master", review_id(current(root, p)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"STOP {exc}")
