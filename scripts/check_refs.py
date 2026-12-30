"""Read-only literal reference hints for static web bundles. Does not fetch or extract."""
import sys, re, zipfile, json, posixpath
from html.parser import HTMLParser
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

if __name__=='__main__':
    if len(sys.argv)!=2:sys.exit('check_refs.py game.zip')
    result=check(sys.argv[1])
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(2 if result['missing'] or result['skipped'] else 0)
