"""Project index and scope checks shared by the loopback server and local CLI."""
from contextlib import closing
import re
import sqlite3
import unicodedata
import uuid

DEFAULT="default"
DEFAULT_NAME="默认工程"


def prefix(key):
    if key==DEFAULT:
        return ""
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{32}",key):
        raise ValueError("无效的工程编号")
    return "/p/"+key


def label(value):
    if not isinstance(value,str):
        raise ValueError("请输入名称")
    name=unicodedata.normalize("NFKC",value.strip())
    if not (1<=len(name)<=48 and name.isprintable()) or name in (".","..") or re.search(r'[\\/:*?"<>|]',name):
        raise ValueError("名称应为 1–48 个可显示字符，不能包含路径或文件名特殊符号")
    return name


def initialize(con):
    con.execute("""CREATE TABLE IF NOT EXISTS projects(
        id TEXT PRIMARY KEY, name TEXT NOT NULL, folded TEXT UNIQUE NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS style_presets(
        id TEXT PRIMARY KEY, name TEXT NOT NULL, folded TEXT UNIQUE NOT NULL,
        params TEXT NOT NULL, created TEXT NOT NULL)""")


def listing(db):
    with closing(sqlite3.connect(db)) as con:
        rows=con.execute("SELECT id,name FROM projects ORDER BY rowid DESC")
        return [dict(id=DEFAULT,name=DEFAULT_NAME)]+[dict(id=k,name=n) for k,n in rows]


def directory(db,key):
    prefix(key)
    if key==DEFAULT:
        return db.parent
    folder=db.parent/"projects"/key
    if (not folder.is_dir() or folder.resolve()!=folder.absolute()
            or folder.is_symlink() or getattr(folder,"is_junction",lambda:False)()):
        raise ValueError("工程不存在或已移动")
    if (folder/db.name).is_symlink():
        raise ValueError("工程数据不可用")
    return folder


def lookup(db,key):
    if key==DEFAULT:
        return DEFAULT_NAME,db.parent
    prefix(key)
    if not db.is_file():
        raise ValueError("工程目录尚未初始化")
    with closing(sqlite3.connect(db)) as con:
        row=con.execute("SELECT name FROM projects WHERE id=?",(key,)).fetchone()
    if not row:
        raise ValueError("工程未登记")
    return row[0],directory(db,key)


def create(db,value):
    name=label(value)
    key=uuid.uuid4().hex
    parent=db.parent/"projects"
    parent.mkdir(exist_ok=True)
    if parent.resolve()!=parent.absolute():
        raise ValueError("工程目录不可用")
    with closing(sqlite3.connect(db)) as con:
        try:
            if name.casefold()==DEFAULT_NAME.casefold():
                raise ValueError("工程名已存在")
            con.execute("INSERT INTO projects VALUES(?,?,?)",(key,name,name.casefold()))
            (parent/key).mkdir()
            con.commit()
        except sqlite3.IntegrityError:
            raise ValueError("工程名已存在") from None
    return dict(id=key,name=name)


def delete(db,key):
    """Remove a project from the index and move its folder to the Windows Recycle Bin."""
    if key==DEFAULT:
        raise ValueError("默认工程不能删除")
    name,folder=lookup(db,key)
    import photo_projects
    summary=photo_projects.files(folder)
    with closing(sqlite3.connect(db)) as con,con:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT rowid,id,name,folded FROM projects WHERE id=?",(key,)).fetchone()
        if not row:
            raise ValueError("工程未登记")
        con.execute("DELETE FROM projects WHERE id=?",(key,))
    try:
        photo_projects.recycle_folder(folder)
    except Exception:
        with closing(sqlite3.connect(db)) as con,con:
            con.execute("INSERT OR IGNORE INTO projects(rowid,id,name,folded) VALUES(?,?,?,?)",row)
        raise
    return dict(id=key,name=name,files=summary["files"],bytes=summary["bytes"])
