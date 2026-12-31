"""Private, loopback-only FrameFetch companion. Run with Python 3.10+."""
import json, os, re, secrets, shutil, signal, subprocess, threading, time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEST = Path.home() / "Downloads" / "FrameFetch"
TOKEN = secrets.token_urlsafe(32)
jobs = {}
lock = threading.RLock()
slots = threading.BoundedSemaphore(2)
base = ["yt-dlp", "--ignore-config", "--no-playlist", "--no-cache-dir",
        "--no-colors", "--socket-timeout", "25", "--retries", "5"]
def inspect_video(url):
    p = subprocess.run(base + ["-J", "--skip-download", url],
                       timeout=100, capture_output=True, text=True)
    if p.returncode:
        raise ValueError("Source unavailable. Check access, dependencies and yt-dlp updates.")
    data = json.loads(p.stdout)
    formats = [f for f in data.get("formats", []) if not f.get("has_drm")]
    heights = sorted({int(f["height"]) for f in formats if f.get("height")
                      and f.get("vcodec") != "none"}, reverse=True)
    if not heights:
        raise ValueError("No available video streams.")
    return dict(title=data.get("title", "Video"), live=bool(data.get("is_live")),
                heights=heights, duration=data.get("duration"))

def attempt(job, url, choice, clip):
    with slots:
        if job["stop"].is_set():
            job.update(state="Cancelled")
            return
        height = "" if choice == "best" else "[height=" + choice + "]"
        fmt = "ba/b" if choice == "audio" else "bv"+height+"+ba/b"+height
        folder = DEST / job["id"]
        try:
            folder.mkdir(parents=True, exist_ok=True)
            args = base + ["--continue", "--fragment-retries", "10", "--newline", "--progress", "--no-overwrites", "-N", "6",
                           "--abort-on-unavailable-fragments", "--merge-output-format", "mkv",
                           "-f", fmt, "-P", str(folder), "-o", "%(id)s.%(ext)s"]
            if job["live"]:
                args += ["--wait-for-video", "15-45"]
            if choice == "audio":
                args += ["-x", "--audio-format", "best"]
            if clip:
                args += ["--download-sections", "*" + clip]
            with subprocess.Popen(args + [url], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, errors="replace", start_new_session=True) as p:
                job.update(proc=p, state="Downloading")
                if job["stop"].is_set():
                    interrupt(job)
                for line in p.stdout:
                    if line.startswith("[download]") and "%" in line:
                        job["detail"] = line[10:].strip()[:140]
                    elif line.startswith(("[Merger]", "[ExtractAudio]")):
                        job["detail"] = "Finishing media…"
                code = p.wait()
            files = [f for f in folder.iterdir() if f.suffix.lower() in
                     {".mp4",".webm",".mkv",".mov",".m4a",".ogg",".opus",".aac",".mp3",".flac",".wav",".ts"}]
            state = "Stopped · check partial files" if job["stop"].is_set() else (
                "Saved" if code == 0 and files else "Failed · check source and free space")
            job.update(state=state, detail=str(folder))
        except Exception:
            job.update(state="Failed · check installation and disk", detail=str(folder))
        finally:
            job.pop("proc", None)

def interrupt(job):
    job["stop"].set()
    p = job.get("proc")
    if p and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGINT)
        except ProcessLookupError:
            pass

def snapshot(j):
    return {k:j[k] for k in ("id","state","detail","title","live","when","vid","choice","clip")}

def persist():
    with lock:
        DEST.mkdir(parents=True,exist_ok=True)
        tmp = DEST / ".history.tmp"
        tmp.write_text(json.dumps([snapshot(j) for j in jobs.values()]))
        tmp.replace(DEST / ".history.json")

def worker(j):
    try:
        if j["stop"].wait(max(0,j["when"]-time.time())):
            j.update(state="Cancelled")
            return
        for retry in range(3):
            if retry and j["stop"].wait(5*retry):
                j.update(state="Cancelled")
                break
            j.update(state="Queued",detail="")
            attempt(j,"https://www.youtube.com/watch?v="+j["vid"],j["choice"],j["clip"])
            if not j["state"].startswith("Failed") or j["live"] or retry==2:
                break
            j.update(state="Retrying")
    finally:
        persist()

def launch(j):
    j.update(stop=threading.Event(),state="Scheduled" if j["when"]>time.time() else "Queued")
    persist()
    threading.Thread(target=worker,args=(j,),daemon=True).start()

def restore():
    path=DEST/".history.json"
    if not path.exists():
        return
    with lock:
        for j in json.loads(path.read_text()):
            if not re.fullmatch("[a-f0-9]{16}",j["id"]) or not re.fullmatch("[A-Za-z0-9_-]{11}",j["vid"]):
                continue
            jobs[j["id"]]=j
            j["stop"]=threading.Event()
            if j["state"] in ("Downloading","Paused","Retrying","Queued","Scheduled"):
                if j["state"]=="Scheduled" and j["when"]>time.time():
                    continue
                j.update(state="Interrupted",detail="Resume manually")
        for j in jobs.values():
            if j["state"]=="Scheduled":
                launch(j)

def control(j,action):
    with lock:
        if action=="stop":
            if j["state"]=="Paused":
                control(j,"resume")
            interrupt(j)
        elif action=="resume" and j["state"]=="Interrupted":
            j.update(when=0)
            launch(j)
        elif action in ("pause","resume") and not j["live"]:
            p=j.get("proc")
            if p and p.poll() is None and j["state"]==("Downloading" if action=="pause" else "Paused"):
                os.killpg(p.pid,signal.SIGSTOP if action=="pause" else signal.SIGCONT)
                j.update(state="Paused" if action=="pause" else "Downloading")
                persist()
        return snapshot(j)

class Handler(BaseHTTPRequestHandler):
    def reply(self, data, status=200, mime="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        for k,v in {"Content-Type":mime, "Cache-Control":"no-store", "X-Frame-Options":"DENY",
                    "Referrer-Policy":"no-referrer","Content-Length":str(len(raw))}.items():
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get("Host") != host or self.path != "/":
            return self.reply({},404)
        html = (ROOT/"index.html").read_text().replace('const session=""', 'const session="'+TOKEN+'"')
        self.reply(html.encode(),mime="text/html; charset=utf-8")

    def do_POST(self):
        if (self.headers.get("Host") != host or self.headers.get("Origin") != origin
                or self.headers.get("X-Session") != TOKEN):
            return self.reply({},403)
        try:
            n = int(self.headers.get("Content-Length",0))
            if not 0 < n < 2048:
                raise ValueError("Invalid request")
            body = json.loads(self.rfile.read(n))
            if self.path=="/history":
                with lock:
                    return self.reply([snapshot(j) for j in jobs.values()])
            if self.path in ("/status","/stop","/pause","/resume"):
                return self.reply(control(jobs[body["id"]],self.path[1:]))
            vid = body["vid"]
            if not re.fullmatch(r"[\w-]{11}",vid,re.ASCII):
                raise ValueError("Invalid YouTube ID")
            url = "https://www.youtube.com/watch?v=" + vid
            if self.path == "/inspect":
                return self.reply(inspect_video(url))
            choice, clip = body["choice"],body["clip"]
            if self.path != "/start" or not re.fullmatch(r"best|audio|[0-9]{2,5}",choice):
                raise ValueError("Invalid selection")
            if clip and (not re.fullmatch(r"[0-9]{1,8}-[0-9]{1,8}",clip)
                         or int(clip.split("-")[0]) >= int(clip.split("-")[1])):
                raise ValueError("Enter start and end seconds in order.")
            with lock:
                key = secrets.token_hex(8)
                when=int(body.get("when",0))
                if not 0<=when<=time.time()+366*86400:
                    raise ValueError("Schedule within the next year.")
                jobs[key]=dict(id=key,vid=vid,title=str(body.get("title",vid))[:160],choice=choice,
                               clip=clip,when=when,live=bool(body.get("live")),detail="")
                launch(jobs[key])
            self.reply(dict(id=key))
        except Exception as e:
            self.reply(dict(error=str(e) if isinstance(e,ValueError) else "Request failed or timed out."),400)

if __name__ == "__main__":
    missing = [x for x in ("yt-dlp","ffmpeg","ffprobe","deno") if not shutil.which(x)]
    if missing:
        raise SystemExit("Missing tools: " + ", ".join(missing))
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        origin = "http://" + host
        print(origin, flush=True)
        restore()
        webbrowser.open(origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            for job in list(jobs.values()):
                control(job,"stop")
