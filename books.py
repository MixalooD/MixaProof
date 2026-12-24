"""Read the data portion of MixaBook files without executing JavaScript."""
import hashlib
import json
import re
from pathlib import Path

decoder = json.JSONDecoder()
TAGS = re.compile(r'<[^>]*>|&(?:\w+|#\w+);')
SINGLE = re.compile(r'__BOOKS[^\n]{0,55}?\[\s*"([\w-]+)"\s*\]\s*=\s*')
MULTI = re.compile(r'Object\.assign\(\s*window\.__BOOKS\s*,\s*')
STRING = re.compile(r'"(?:[^"\\]|\\.)*"')

def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()

def parse(raw):
    one = SINGLE.search(raw)
    multi = MULTI.search(raw)
    if multi and (not one or multi.start() < one.start()):
        start = multi.end()
        data, end = decoder.raw_decode(raw, start)
        return data, start, end, data
    if one:
        start = one.end()
        obj, end = decoder.raw_decode(raw, start)
        return {one[1]: obj}, start, end, obj
    studies = re.search(r'__BOOKS\.boris_studies\s*=\s*\{\s*n:\s*\{\},\s*b:\s*(?=\[)', raw)
    if studies:
        start = studies.end()
        end = raw.index('] }',start)+1
        rows = json.loads(re.sub(r',\s*\]$',']',raw[start:end]))
        return {'boris_studies':dict(b=rows,n={})},start,end,rows
    raise ValueError("Неизвестный формат данных")

def parts(book):
    for i,row in enumerate(book['b']):
        if row[0] not in ('note','fig','img') and len(row)>1 and isinstance(row[1],str):
            yield ['b',i,1],row
    for key,note in (book.get('n') or {}).items():
        if isinstance(note,list):
            for i,value in enumerate(note[:2]):
                if isinstance(value,str):
                    yield ['n',key,i],note

def apply(root, batch):
    """Validate the whole batch, rewrite only changed string literals."""
    if not isinstance(batch,list) or not 1<=len(batch)<=200:
        raise ValueError("Пакет должен содержать от 1 до 200 правок")
    groups={}
    for file,sha,book,part,offset,old,new in batch:
        if not re.fullmatch(r'b-[A-Za-z0-9_-]+\.js',file):
            raise ValueError('Не файл книги')
        if not old or len(old)>200 or len(new)>200 or old==new or re.search(r'[<>&\x00-\x1f\u2028\u2029]',new):
            raise ValueError('Недопустимая замена')
        groups.setdefault((file,sha),{}).setdefault((book,tuple(part)),[]).append((offset,old,new))
    pending={}
    for (file,sha),edits in groups.items():
        path=Path(root)/'data'/file
        if path.is_symlink() or path.resolve().parent!=Path(root).resolve()/'data':
            raise ValueError('Путь за пределами data')
        raw=path.read_bytes().decode()
        if digest(raw)!=sha:
            raise ValueError('Изменилась книга '+file+'. Обновите отчёт.')
        books,start,end,obj=parse(raw)
        for key in {k for k,_ in edits}:
            for part,row in parts(books[key]):
                text=row[part[-1]]
                limit=len(text)
                for off,old,new in sorted(edits.pop((key,tuple(part)),[]),reverse=True):
                    z=off+len(old)
                    if off<0 or z>limit or text[off:z]!=old or any(m.start()<z and m.end()>off for m in TAGS.finditer(text)):
                        raise ValueError('Пересечение правок или повреждение разметки')
                    text=text[:off]+new+text[z:]
                    limit=off
                row[part[-1]]=text
        if edits:
            raise ValueError('Неизвестный блок')
        # Preserve whitespace, JS wrappers and unrelated escape sequences byte for byte.
        new_strings=iter(STRING.finditer(json.dumps(obj,ensure_ascii=False)))
        def swap(m):
            s=next(new_strings)[0]
            return m[0] if m[0]==s or json.loads(m[0])==json.loads(s) else s
        changed=raw[:start]+STRING.sub(swap,raw[start:end])+raw[end:]
        if parse(changed)[0]!=books:
            raise ValueError('Контрольная проверка не пройдена')
        pending[path]=changed
    for path,text in pending.items():
        path.write_bytes(text.encode())

if __name__=='__main__':
    import os
    apply('.',json.loads(os.environ['EDITS']))
