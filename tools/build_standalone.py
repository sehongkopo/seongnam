#!/usr/bin/env python3
"""서버 없이 파일 하나로 열리는 모니터를 만든다.

  python tools/build_standalone.py [xlsx.full.min.js 경로]

결과
  standalone/미생물배양기모니터.html  (루트의 배양기 모니터)
  standalone/FPLC정제모니터.html      (fplc/)

- 기본 기록(data.csv, fplc/data.txt)은 gzip + base64 로 넣고 브라우저의 DecompressionStream 으로 푼다.
- common.js 를 안에 넣는다.
- 관리자 화면은 같은 파일 안의 iframe(srcdoc)으로 열어 저장소(IndexedDB, localStorage)를 모니터와 공유한다.
  file:// 에서 파일마다 출처가 다른 브라우저(Firefox)에서도 설정이 모니터에 반영된다.
- xlsx 라이브러리 경로를 주면 함께 넣어 인터넷 없이도 엑셀을 읽는다.
"""
import base64, gzip, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUTDIR = ROOT / 'standalone'
LIB = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8') if len(sys.argv) > 1 else None

TARGETS = [
    dict(src=ROOT, data='data.csv', out='미생물배양기모니터.html',
         fetch_old="""    const r = await fetch('data.csv', { cache: 'no-cache' });
    if (!r.ok) throw new Error('data.csv 를 받지 못했습니다 (' + r.status + ')');
    const rows = parseCSV(await r.text());""",
         fetch_new="""    const rows = parseCSV(new TextDecoder().decode(await FM_DEFAULT()));"""),
    dict(src=ROOT / 'fplc', data='data.txt', out='FPLC정제모니터.html',
         fetch_old="""    const r = await fetch('data.txt', { cache: 'no-cache' });
    if (!r.ok) throw new Error('data.txt 를 받지 못했습니다 (' + r.status + ')');
    const rows = parseTable(decode(await r.arrayBuffer()));""",
         fetch_new="""    const rows = parseTable(decode(await FM_DEFAULT()));"""),
]

# 기본 기록을 ArrayBuffer 로 돌려준다. 관리자 iframe 에서는 부모 창의 것을 쓴다.
GETTER = """
const FM_DEFAULT = () => {
  const f = window.FM_DEFAULT_DATA || (window.parent !== window && window.parent.FM_DEFAULT_DATA);
  if (!f) throw new Error('기본 데이터가 이 파일에 없습니다');
  return f();
};
"""
LOADER = """
window.FM_DEFAULT_DATA = (() => {
  let p = null;
  return () => p || (p = (async () => {
    if (!('DecompressionStream' in window)) throw new Error('이 브라우저는 압축 해제를 지원하지 않습니다. 최신 Chrome, Edge, Firefox, Safari 로 여세요.');
    const bin = Uint8Array.from(atob(document.getElementById('fm-data').textContent.trim()), c => c.charCodeAt(0));
    const s = new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'));
    return await new Response(s).arrayBuffer();
  })());
})();
"""
OVERLAY = """
<style>
#adminLayer{position:fixed;inset:0;z-index:1000;border:0;width:100vw;height:100vh;background:var(--bg,#fff);display:none}
#adminLayer.on{display:block}
</style>
<iframe id="adminLayer" title="모니터 관리자"></iframe>
<script>
const FM_ADMIN_HTML = %s;
(() => {
  const f = document.getElementById('adminLayer');
  const open = () => { if (!f.srcdoc) f.srcdoc = FM_ADMIN_HTML; f.classList.add('on'); document.documentElement.style.overflow = 'hidden'; };
  window.FM_closeAdmin = () => { f.classList.remove('on'); document.documentElement.style.overflow = ''; if (location.hash === '#admin') history.replaceState(null, '', location.pathname + location.search); };
  document.getElementById('openAdmin').onclick = e => { e.preventDefault(); open(); };
  if (location.hash === '#admin') open();
})();
</script>
"""

def must_replace(s, old, new):
    if s.count(old) != 1:
        raise SystemExit(f'치환 대상이 정확히 1개가 아닙니다 ({s.count(old)}): {old[:60]!r}')
    return s.replace(old, new)

def inline_js(code):
    return '<script>\n' + code.replace('</script', '<\\/script') + '\n</script>'

def build(t):
    src, data = t['src'], t['data']
    common = (src / 'common.js').read_text(encoding='utf-8')
    common = GETTER + must_replace(common, t['fetch_old'], t['fetch_new'])

    admin = (src / 'admin.html').read_text(encoding='utf-8')
    admin = must_replace(admin, '<script src="common.js"></script>', inline_js(common))
    admin = must_replace(admin, '<a href="./">모니터로 돌아가기</a>',
        '<a href="#" onclick="parent.FM_closeAdmin&&parent.FM_closeAdmin();return false">모니터로 돌아가기</a>')
    admin = admin.replace(f'기본 데이터 {data} 로', '기본 데이터로')
    if LIB:
        admin = must_replace(admin, '<script>\n{', inline_js(LIB) + '\n<script>\n{')

    b64 = base64.b64encode(gzip.compress((src / data).read_bytes(), 9)).decode()
    page = (src / 'index.html').read_text(encoding='utf-8')
    page = must_replace(page, '<script src="common.js"></script>',
        f'<script type="text/plain" id="fm-data">{b64}</script>\n' + inline_js(LOADER + common))
    page = must_replace(page, '<a href="admin.html">관리자</a>', '<a href="#" id="openAdmin">관리자</a>')
    page = must_replace(page, '</body>',
        OVERLAY % json.dumps(admin, ensure_ascii=False).replace('</', '<\\/') + '</body>')

    out = OUTDIR / t['out']
    out.write_text(page, encoding='utf-8')
    print(out, f'{out.stat().st_size/1e6:.2f} MB')

OUTDIR.mkdir(exist_ok=True)
for t in TARGETS:
    build(t)
print('엑셀 라이브러리 포함' if LIB else '엑셀 읽기는 인터넷 필요')
