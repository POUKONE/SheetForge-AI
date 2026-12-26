"""Small in-process workbook index. Only evaluate an allowlist of Excel patterns."""
import hashlib
import re
import threading
import time
from functools import lru_cache
from collections import defaultdict, Counter
from decimal import Decimal
import pandas as pd
from openpyxl.utils import column_index_from_string
from .excel_reader import read_excel_file
from .status_counts import AVG, OPS, _key, parse_conditional_formula
from .dialogue import norm

R = r"('(?:[^']|'')+'|[\w.]+)!\$?([A-Z]+)\$?(\d+):\$?([A-Z]+)\$?(\d+)"
CELL = r"\$?([A-Z]+)\$?(\d+)"
COUNT = re.compile(r"=COUNTIF\("+R+","+CELL+r"\)",re.I)
INDEX = re.compile(r"=INDEX\("+R+r",MATCH\("+CELL+","+R+r",0\)\)",re.I)
SUM = re.compile(r"=SUMIFS\("+R+","+R+","+CELL+","+R+r',"([^"*?~]+)"\)',re.I)
SIMPLE = re.compile(r"=(COUNTA|AVERAGE|SUM)\("+R+r"\)",re.I)
RATE = re.compile(r'=COUNTIF\('+R+r',"([^"*?~]+)"\)/COUNTA\('+R+r'\)',re.I)
SUMIF = re.compile(r'=SUMIF\('+R+','+CELL+','+R+r'\)',re.I)
PRODUCT = re.compile("="+CELL+r"\*"+CELL,re.I)


def calculate(sheets):
    data = {n:list(f.itertuples(index=False,name=None)) for n,f in sheets.items()}
    lines = {n:dict(zip(f.attrs['excel_rows'], rows)) for n,rows in data.items() for f in [sheets[n]]}
    skipped, done, zeros = Counter(), Counter(), Counter()
    fallback_rows=defaultdict(set)
    budget = [2000000]

    def col(letter):
        return column_index_from_string(letter.upper())-1

    def region(args):
        n,c,i,d,j = args
        n = n.strip("'").replace("''","'")
        if c != d or n not in sheets or int(i)<=sheets[n].attrs['header_row'] or int(j)<int(i):
            raise ValueError
        return n,col(c),int(i),int(j)

    @lru_cache(maxsize=128)
    def aggregate(kind, keys, values=None, criteria=None, label=None):
        n,k,start,end = keys
        for other in (values,criteria):
            if other and (other[0]!=n or other[2:]!=(start,end)):
                raise ValueError
        totals,counts,lookup = defaultdict(Decimal),Counter(),{}
        budget[0] -= len(lines[n])
        if budget[0]<0:
            raise ValueError
        for pos,row in lines[n].items():
            if not start<=pos<=end or row[k] is None:
                continue
            key = _key(row[k])
            if criteria and str(resolve(n,pos,criteria[1])).casefold()!=label.casefold():
                continue
            if values:
                value = resolve(n,pos,values[1])
                if kind=="index":
                    lookup.setdefault(key,value)
                    continue
                if value is None:
                    continue
                if type(value) not in (int,float):
                    raise ValueError
                totals[key]+=Decimal(str(value))
            counts[key]+=1
        if kind=="avg":
            return {k:float(v/counts[k]) for k,v in totals.items()}
        return dict(index=lookup,count=counts,sum=totals)[kind]

    @lru_cache(maxsize=64)
    def vector(area):
        n,j,a,b=area
        budget[0]-=len(lines[n])
        if budget[0]<0:
            raise ValueError
        return [resolve(n,i,j) for i in lines[n] if a<=i<=b and lines[n][i][j] is not None]

    @lru_cache(maxsize=100000)
    def resolve(n,i,j):
        raw = lines[n][i][j]
        if not isinstance(raw,str) or not raw.startswith("="):
            return raw
        def cell(c,r):
            if int(r)!=i:
                raise ValueError
            return resolve(n,i,col(c))
        rule = parse_conditional_formula(raw)
        if rule:
            ref = re.fullmatch(CELL,rule['reference'])
            if not ref:
                raise ValueError
            x = cell(*ref.groups())
            if type(x) not in (float,int):
                raise ValueError
            return rule["true_value" if OPS[rule['operator']](x,rule['threshold']) else "false_value"]
        m = AVG.fullmatch(raw)
        if m:
            a,b,c,d,e,f,g,h,u,v=m.groups()
            avgs=aggregate("avg",region((a,b,c,b,d)),region((g,h,u,h,v)))
            key=_key(cell(e,f))
            if key not in avgs:
                zeros[n,j]+=1
                fallback_rows[n,j].add(i)
            return avgs.get(key,0)
        clean=re.sub(r'\s*([,;()])\s*',r'\1',raw).replace(';',',')
        if m:=SIMPLE.fullmatch(clean):
            values=vector(region(m.groups()[1:]))
            if m[1].upper()=='COUNTA':
                return len(values)
            total=sum(values)
            return total/len(values) if m[1].upper()=='AVERAGE' else total
        if m:=RATE.fullmatch(clean):
            t=m.groups()
            return sum(str(x).casefold()==t[5].casefold() for x in vector(region(t[:5])))/len(vector(region(t[6:])))
        if m:=SUMIF.fullmatch(clean):
            t=m.groups()
            return float(aggregate('sum',region(t[:5]),region(t[7:])).get(_key(cell(*t[5:7])),0))
        if m:=COUNT.fullmatch(clean):
            t=m.groups()
            return aggregate('count',region(t[:5]))[_key(cell(*t[5:]))]
        if m:=INDEX.fullmatch(clean):
            t=m.groups()
            return aggregate('index',region(t[7:]),region(t[:5]))[_key(cell(*t[5:7]))]
        if m:=SUM.fullmatch(clean):
            t=m.groups()
            return float(aggregate('sum',region(t[5:10]),region(t[:5]),region(t[12:17]),t[17]).get(_key(cell(*t[10:12])),0))
        if m:=PRODUCT.fullmatch(clean):
            a,b,c,d=m.groups()
            x,y=cell(a,b),cell(c,d)
            if type(x) in (float,int) and type(y) in (float,int):
                return x*y
        raise ValueError

    output={}
    for n,f in sheets.items():
        out=[]
        for i,row in lines[n].items():
            cells=list(row)
            for j,x in enumerate(row):
                if isinstance(x,str) and x.startswith('='):
                    try:
                        cells[j]=resolve(n,i,j)
                        done[n]+=1
                    except (ValueError,TypeError,IndexError,KeyError,RecursionError,ArithmeticError):
                        skipped[n]+=1
            out.append(cells)
        frame=pd.DataFrame(out,columns=f.columns,dtype=object)
        frame.attrs.update(f.attrs)
        frame.attrs["fallback_rows"]={f.columns[j]:v for (sheet,j),v in fallback_rows.items() if sheet==n}
        frame.attrs.update(recomputed=done[n],unsupported=skipped[n],
                           fallback={f.columns[j]:v for (sheet,j),v in zeros.items() if sheet==n})
        output[n]=frame
    vector.cache_clear()
    resolve.cache_clear()
    aggregate.cache_clear()
    return output


def index(sheets):
    for name,f in sheets.items():
        labels={}
        for c in f:
            series=f[c].dropna()
            if series.nunique()<=250 and all(isinstance(v,str) for v in series):
                labels[c]=[v for v in series.unique() if isinstance(v,str) and not v.startswith('=') and 1<len(v)<=80]
        f.attrs['labels']=labels
        f.attrs['links']=[]
        for other,g in sheets.items():
            if name==other or g.empty:
                continue
            for key in f.columns.intersection(g.columns):
                if not re.search(r'(^id_|_id$|^code_|^matricule$)',norm(key)):
                    continue
                if g[key].notna().all() and g[key].is_unique and f[key].notna().all() and f[key].isin(g[key]).all():
                    f.attrs['links'].append((other,key))
    return sheets


_lock=threading.Lock()
_cache={}


def forget():
    with _lock:
        _cache.clear()


def catalog(filename,raw,header_row=None,sheets=None):
    if not filename.lower().endswith('.xlsx'):
        raise ValueError('Fichier .xlsx attendu.')
    key=(hashlib.sha256(raw).digest(),header_row)
    with _lock:
        for old,(stamp,_) in list(_cache.items()):
            if time.monotonic()-stamp>600:
                del _cache[old]
        if key in _cache:
            return _cache[key][1]
    result=index(calculate(sheets if sheets is not None else read_excel_file(filename,raw,header_row=header_row)))
    with _lock:
        if len(_cache)>=2:
            del _cache[next(iter(_cache))]
        _cache[key]=(time.monotonic(),result)
    return result
