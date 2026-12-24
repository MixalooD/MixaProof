from pathlib import Path
import json,sys,shutil,tempfile
from books import parse,digest,parts,apply

def reject(root,batch):
    try: apply(root,batch)
    except ValueError:return
    raise AssertionError('Принят неверный пакет')

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)/'data'
    folder.mkdir()
    for file in ('b-paradise.js','b-pushkin.js','b-boris-studies.js','b-e_medea.js'):
        target=folder/file
        shutil.copy(Path(sys.argv[1])/'data'/file,target)
        raw=target.read_bytes().decode()
        data=parse(raw)[0]
        key=next(iter(data))
        batch=[]
        for kind in ('b','n'):
            for part,row in parts(data[key]):
                value=row[part[-1]]
                if part[0]==kind and value and value[0].isalpha():
                    batch.append([file,digest(raw),key,part,0,value[0],'Жж'])
                    break
        assert batch
        reject(tmp,batch+batch)
        reject(tmp,[batch[0][:-1]+['<a>']])
        assert raw==target.read_bytes().decode()
        apply(tmp,batch)
        updated=parse(target.read_text())[0]
        for _,_,_,(kind,index,col),*rest in batch:
            assert updated[key][kind][index][col]=='Жж'+data[key][kind][index][col][1:]
        reject(tmp,batch)
        print(file,'OK')
