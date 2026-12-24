import collections,html,json,os,re,shutil,subprocess,sys
from pathlib import Path
from books import parse,parts,digest,TAGS,decoder

root=Path(sys.argv[1])
out=Path(sys.argv[2])
cache=Path('.cache')
cache.mkdir(exist_ok=True)
out.mkdir(exist_ok=True,parents=True)
titles={'iliad':'Илиада','odyssey':'Одиссея','boris_studies':'Исследования о «Борисе Годунове»','e_about':'Драматургия Еврипида'}
index=(root/'index.html').read_text()
for key,t in re.findall(r"^\s*(\w+):\s*(?:\{\s*title:\s*|\[)'([^']+)'",index,re.M):
    if re.search('[А-Яа-я]',t):
        titles.setdefault(key,t)
for key,t in re.findall(r"\['([a-z]+)', '([^']+)', '[^']+', '[^']*до н\. э\.",index):
    titles['e_'+key]=t
titles.update(apelsiny='Любовь к трём апельсинам', voron='Ворон', peterburg='Петербург',
              e_iphtaur='Ифигения в Тавриде · Еврипид', goethe_iphigenia='Ифигения в Тавриде · Гёте',
              e_about='О Еврипиде', e_bacchaez='Вакханки · Зелинский',e_bacchae='Вакханки · Анненский')
spell=shutil.which('hunspell')
if not spell and os.getenv('CI'):
    raise RuntimeError('Нужен Hunspell')
deep=os.getenv('DEEP','')
lt=None
word=re.compile(r'(?<![\w-])[а-яё]{4,}(?![\w-])')
mix=re.compile(r'\b(?=\w*[а-яё])(?=\w*[a-z])[а-яёa-z]+\b',re.I)
trans=str.maketrans('AaBCcEeHKkMOoPpT Xxy'.replace(' ',''),'АаВСсЕеНКкМОоРрТХху')
rules=[
 ('Знак',re.compile(r'[@#�\u200b\ufeff]+|[|]{2,}'),''),
 ('Пробел',re.compile(r'(?<=\S)[ \t]{2,}(?=\S)'),' '),
 ('Пробел',re.compile(r'(?<=[а-яёА-ЯЁ])[ \t]+(?=[,.;:!?])'),''),
 ('Стык слов',re.compile(r'(?<=[а-яё])[,;:](?=[а-яёА-ЯЁ])'),None),
 ('Повтор',re.compile(r'\b([а-яё]{3,}) +\1\b',re.I),None),
 ('Распознавание',re.compile(r'\b[а-яё]+\d+[а-яё]+\b',re.I),None),
 ('Алфавит',mix,None)]
def clean(t):
    return html.unescape(re.sub('<[^>]*>','',t)).strip()
def dump(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':')))
def scan(key,book,extended):
    global lt
    rows=[]; chapter='Начало'; previous=''; words={}; 
    notes=book.get('n') or {}
    def add(kind,a,z,new=None,tip='',locked=False):
        old=t[a:z]
        # Keep spaces adjacent to the marked substring.
        context=[html.unescape(re.sub('<[^>]*>','',t[:a]))[-85:],old if not locked else clean(old),html.unescape(re.sub('<[^>]*>','',t[z:]))[:85]]
        rows.append(dict(kind=kind,chapter=chapter,part=part,offset=a,ctx=context,new=new,tip=tip,locked=locked or len(old)>200))
    for part,row in parts(book):
        t=row[part[-1]]
        if part[0]=='n':
            chapter='Примечание '+str(part[1])
        elif row[0] in ('act','h1','h2','scene'):
            chapter=clean(t)[:100]
        if row[0]=='p' and len(t)>50 and t==previous:
            add('Дубль',0,min(len(t),80),None,'Два одинаковых абзаца подряд',True)
        previous=t
        for m in re.finditer(r'\bdata-n=["\x27]([^"\x27]+)["\x27]',t):
            if m[1] not in notes:
                add('Сноска',*m.span(1),None,'Нет текста примечания',True)
        for m in re.finditer(r'href="#([\w-]+)@(\d+)"',t):
            if m[1] not in sizes or int(m[2])>=sizes[m[1]]:
                add('Сноска',m.start(1),m.end(2),None,'Проверьте адрес блока',True)
        masked=TAGS.sub(lambda m:'\0'*len(m[0]),t)
        masked=re.sub(r'https?://[^\s\x00]+|[\w.+-]+@[\w.-]+\.\w+',lambda m:'\0'*len(m[0]),masked)
        for kind,rule,new in rules:
            for m in rule.finditer(masked):
                value=new
                if kind=='Алфавит':
                    s=m[0].translate(trans)
                    value=None if re.search('[a-zA-Z]',s) else s
                if kind=='Стык слов':value=m[0]+' '
                if kind=='Повтор':value=m[1]
                if kind=='Знак' and '�' in m[0]:value=None
                add(kind,*m.span(),value)
        if spell:
            for m in word.finditer(masked):
                rec=words.setdefault(m[0],[part,chapter,m.start(),0])
                rec[3]+=1
        if extended and part[0]=='b' and row[0]=='p' and 15<len(t)<10000:
            if lt is None:
                import language_tool_python
                lt=language_tool_python.LanguageTool('ru')
            for hit in lt.check(masked.replace('\0',' ')):
                a=hit.offset; z=a+hit.error_length
                if a<z<=len(t) and '\0' not in masked[a:z] and getattr(hit,'rule_issue_type','')!='misspelling':
                    add('Грамматика',a,z,next(iter(hit.replacements),None),hit.message)
    if spell and words:
        result=subprocess.run([spell,'-d','ru_RU','-i','UTF-8','-l'],input='\n'.join(words)+'\n',text=True,capture_output=True,check=True)
        if 'error' in result.stderr.lower():raise RuntimeError(result.stderr)
        unknown=set(result.stdout.splitlines())&words.keys()
        known=words.keys()-unknown
        # Compare to spell-checked forms used elsewhere in the same work.
        patterns=collections.defaultdict(set)
        for v in known:
            if len(v)>30:continue
            for i in range(len(v)):
                patterns[v[:i]+v[i+1:]].add(v)
        def suggest(w):
            if len(w)>30:return
            candidates=set(patterns.get(w,()))
            for i in range(len(w)):
                short=w[:i]+w[i+1:]
                if short in known:candidates.add(short)
                for v in patterns.get(short,()):
                    if v[:i]==w[:i] and v[i+1:]==w[i+1:]:candidates.add(v)
                if i:
                    rev=w[:i-1]+w[i]+w[i-1]+w[i+1:]
                    if rev in known:candidates.add(rev)
            if candidates:return min(candidates,key=lambda v:(-words[v][3],v))
        for w in sorted(unknown,key=lambda w:(words[w][3],w)):
            part,chapter,a,n=words[w]
            t=book[part[0]][part[1]][part[2]]
            guess=suggest(w)
            add('Словарь',a,a+len(w),guess,('Вариант из этой книги. ' if guess else '')+f'Нет в словаре · в тексте {n} раз. Показано первое вхождение.')
    return rows
def files():
    for path in sorted((root/'data').glob('b-*.js')):
        s=path.read_bytes().decode()
        books=parse(s)[0]
        for m in re.finditer(r'(?:__PUSHKIN\s*=\s*|__BAKHTIN\s*\|\|=\s*\{\},\s*)(?=\{)',s):
            for k,v in decoder.raw_decode(s,m.end())[0].items():
                titles[k]=v if isinstance(v,str) else v['title']
        yield path.name,digest(s),books
sources=list(files())
sizes={k:len(v['b']) for _,_,books in sources for k,v in books.items()}
if not sizes or len(sizes)!=sum(len(x[2]) for x in sources):raise ValueError('Пустая библиотека или повтор ID')
if deep and deep not in sizes:raise ValueError('Нет такой книги: '+deep)
ver=digest(Path('scan.py').read_text()+Path('books.py').read_text()+str(bool(spell))+str(sorted(sizes.items())))
catalog=[]
for name,sha,books in sources:
    for key,book in books.items():
        if not re.fullmatch(r'[\w-]+',key):raise ValueError(key)
        target=cache/(digest(ver+sha+key)+'.json')
        if not target.exists() or key==deep:
            issues=scan(key,book,key==deep)
            dump(target,dict(sha=sha,issues=issues,deep=key==deep))
        data=json.loads(target.read_text())
        shutil.copyfile(target,out/(key+'.json'))
        counts=collections.Counter(r['kind'] for r in data['issues'])
        catalog.append(dict(id=key,file=name,sha=sha,title=titles.get(key,key),blocks=sizes[key],counts=counts,deep=data['deep']))
        print(key,sizes[key],sum(counts.values()),flush=True)
if lt:lt.close()
print('Без заглавий:', [b['id'] for b in catalog if b['title']==b['id']])
print('Книг и разделов:', len(catalog), 'Блоков:', sum(sizes.values()))
dump(out/'catalog.json',dict(books=catalog,rev=os.getenv('REV','local'),spell=bool(spell)))
