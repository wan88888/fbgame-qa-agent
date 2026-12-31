"""Read-only literal reference hints for static web bundles. Does not fetch or extract."""
import sys, re, zipfile, json, posixpath
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit,unquote

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs=[]
        self.base=''
        self.code=[]
        self.active=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='base': self.base=a.get('href') or ''
        if tag in ('style','script'): self.active=True
        if tag in ('script','img','audio','video','source','iframe','track','embed','input'):
            self.refs.append(a.get('src'))
        if tag=='video': self.refs.append(a.get('poster'))
        if tag=='link' and (a.get('rel') or '').lower() in ('icon','stylesheet','preload','modulepreload'):
            self.refs.append(a.get('href'))
        if a.get('style'): self.code.append(a['style'])
    def handle_data(self,data):
        if self.active: self.code.append(data)
    def handle_endtag(self,tag):
        if tag in ('style','script'): self.active=False

css=re.compile(r"""url\(\s*["']?([^'"()\s]+)["']?\s*\)""",re.I)
audio=re.compile(r"""\bnew\s+Audio\s*\(\s*['"]([^'"\n]+)['"]\s*\)""")
module=re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)["'](\.{1,2}/[^'"\n]+)["']""")
def check(path):
    issues=[];skipped=[];count=0;size=0
    with zipfile.ZipFile(path) as z:
        names=set(z.namelist())
        def inspect(src,base,ref,kind):
            nonlocal count
            if not ref or ref.startswith(('#','data:','blob:')):return
            try:
                u=urlsplit(urljoin(urljoin('https://local.invalid/',base),ref.strip()))
            except ValueError:
                skipped.append(src); return
            if u.hostname!='local.invalid':return
            name=unquote(u.path).lstrip('/')
            count+=1
            if name not in names and posixpath.join(name,'index.html') not in names:
                issues.append([src,kind,name[:220]])
        for item in z.infolist():
            src=item.filename
            ext=posixpath.splitext(src)[1].lower()
            if ext not in ('.html','.js','.mjs','.css'):continue
            if item.file_size>8*1024**2 or size+item.file_size>64*1024**2:
                skipped.append(src);continue
            text=z.read(item).decode('utf-8-sig',errors='replace')
            size+=item.file_size
            base=src
            if ext=='.html':
                page=Page();page.feed(text)
                base=urljoin(src,page.base)
                for r in page.refs:inspect(src,base,r,'html')
                text='\n'.join(page.code)
            if ext in ('.html','.css'):
                for r in css.findall(text):inspect(src,base,r,'css')
            if ext!='.css':
                for r in audio.findall(text):inspect(src,base if ext=='.html' else 'index.html',r,'audio')
                for r in module.findall(text):inspect(src,base,r,'module')
    return dict(scannedReferences=count,missing=issues,skipped=skipped)


def language_strings(path):
    """Read only explicitly supplied locale files. Paths use JSON Pointer escaping."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024**2:
        raise ValueError('语言文件须为不超过 8 MiB 的普通文件 ' + path.name)
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('重复语言键，请先核实 ' + path.name)
        return obj

    root = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)
    if not isinstance(root, (dict, list)):
        raise ValueError('语言文件须为 JSON 对象或数组 ' + path.name)
    strings = {}
    def visit(value, key):
        if isinstance(value, str):
            strings[key] = value
        elif isinstance(value, (dict, list)):
            items = value.items() if isinstance(value, dict) else enumerate(value)
            for name, child in items:
                visit(child, key + '/' + str(name).replace('~', '~0').replace('/', '~1'))
    visit(root, '')
    return strings


def check_locales(base, targets):
    reference = language_strings(base)
    if not reference:
        raise ValueError('基准文件没有可对照的文案')
    result = []
    for target in targets:
        if target.samefile(base):
            raise ValueError('请提供不同于基准的语言文件')
        translated = language_strings(target)
        missing, empty, unchanged = [], [], []
        for key, original in reference.items():
            if not original.strip():
                continue
            if key not in translated:
                missing.append(key)
            elif not translated[key].strip():
                empty.append(key)
            elif original.strip() == translated[key].strip():
                unchanged.append(key)
        result.append(dict(file=target.name, missingOrNonText=missing, empty=empty, unchanged=unchanged))
    return dict(base=base.name, languages=result,
                note='D17 仅作复核线索。核实分包、回退和允许同文的专名，再实测切换语言后的页面。')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--locales']:
        if len(sys.argv) < 4:
            sys.exit('check_refs.py --locales base.json target.json [target2.json ...]')
        try:
            result = check_locales(Path(sys.argv[2]), [Path(x) for x in sys.argv[3:]])
        except (ValueError, OSError, RecursionError) as exc:
            sys.exit(str(exc))
        review = any(row['missingOrNonText'] or row['empty'] or row['unchanged']
                     for row in result['languages'])
    else:
        if len(sys.argv) != 2:
            sys.exit('check_refs.py game.zip')
        result = check(sys.argv[1])
        review = result['missing'] or result['skipped']
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(2 if review else 0)
