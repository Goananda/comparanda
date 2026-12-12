"""Download every motif page of the Berezkin & Duvakin catalogue that is not on disk yet.

usage: python3 -I fetch_all.py <pages_dir> [workers=2] [pause=1.0]
Polite: each worker waits <pause> seconds after every request (2 workers = about one request
per second in total).  Failed requests are retried up to three times.  Progress goes to
<pages_dir>/fetch_log.tsv and <pages_dir>/fetch_progress.txt. Only a complete download writes DONE.
"""
import os, queue, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import motif_index, page_present

pages = sys.argv[1]
workers = int(sys.argv[2]) if len(sys.argv) > 2 else 2
pause = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
tag = sys.argv[4] if len(sys.argv) > 4 else ''          # 'reverse' = start from the end of the index
BASE = 'https://www.ruthenia.ru/folklore/berezkin/'

done = Path(pages) / ('DONE' + tag)
done.unlink(missing_ok=True)
codes = motif_index(pages)
todo = [c for c in codes if not page_present(pages, c)]
print(f'pages in index: {len(codes)}; to download: {len(todo)}', flush=True)

if tag == 'reverse':
    todo.reverse()
q = queue.Queue()
for c in todo:
    q.put((c, 0))
lock = threading.Lock()
stat = dict(ok=0, fail=0, bytes=0)
failed = []
t0 = time.time()


def work():
    while True:
        try:
            code, tries = q.get_nowait()
        except queue.Empty:
            return
        path = os.path.join(pages, code + '.html')
        if page_present(pages, code):      # fetched meanwhile by another run
            continue
        t1 = time.time()
        r = subprocess.run(['curl', '-sS', '-m', '180', '-o', path + '.part' + tag, '-w', '%{http_code}', BASE + code + '.html'],
                           capture_output=True, text=True)
        http = r.stdout.strip()
        size = os.path.getsize(path + '.part' + tag) if os.path.exists(path + '.part' + tag) else 0
        good = r.returncode == 0 and http == '200' and size > 500
        with lock:
            log.write(f'{code}\t{http}\t{size}\t{time.time() - t1:.2f}\n'); log.flush()
            if good:
                os.replace(path + '.part' + tag, path)
                stat['ok'] += 1; stat['bytes'] += size
            else:
                if os.path.exists(path + '.part' + tag):
                    os.remove(path + '.part' + tag)
                if tries < 3:
                    q.put((code, tries + 1))
                else:
                    stat['fail'] += 1; failed.append((code, http))
            n = stat['ok'] + stat['fail']
            if n % 100 == 0 or q.empty():
                with open(os.path.join(pages, f'fetch_progress{tag}.txt'), 'w') as f:
                    f.write(f"{stat['ok']} ok, {stat['fail']} failed, {q.qsize()} left, {stat['bytes'] / 1e6:.1f} MB, {time.time() - t0:.0f} s\n")
        time.sleep(pause if good or tries == 3 else pause + 4 * (tries + 1))


with open(os.path.join(pages, 'fetch_log.tsv'), 'a', encoding='utf-8') as log:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work) for _ in range(workers)]
        for future in futures:
            future.result()  # propagate worker errors to the build
msg = f"finished: {stat['ok']} ok, {stat['fail']} failed {failed[:20]}, {stat['bytes'] / 1e6:.1f} MB, {time.time() - t0:.0f} s"
print(msg, flush=True)
missing = [c for c in codes if not page_present(pages, c)]
if failed or missing:
    raise SystemExit(f'Incomplete catalogue: {len(missing)} missing pages {missing[:20]}. Rerun to retry.')
done.write_text(msg + '\n', encoding='utf-8')
