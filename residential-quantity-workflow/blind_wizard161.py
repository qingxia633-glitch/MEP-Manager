"""Local rehearsal only. No formal input selector or project folder discovery."""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys

ACTORS=('预算员','模拟员')
MODES=('K0','K1')


def plain(path):
    if path.is_symlink() or path.is_junction() or path.resolve()!=path.absolute():
        raise ValueError('隔离目录存在路径重定向，请核查本机目录')
    return path


def prepare(root,actor,mode,pin):
    if actor not in ACTORS or mode not in MODES or not re.fullmatch('[a-f0-9]{64}',pin):
        raise ValueError('请使用配套的演练入口')
    home=plain(root/actor/mode)
    home.mkdir(parents=True,exist_ok=True)
    receipt=plain(home/'演练身份.json')
    record=dict(actor=actor,mode=mode,package=pin,formal='NOT_RUN')
    if receipt.exists():
        if json.loads(receipt.read_bytes())!=record:
            raise ValueError('程序或演练身份已变化，停止继续')
        return '继续'
    if any(home.iterdir()):
        raise ValueError('首次环境已有项目或缓存，停止启动。原文件保留')
    with receipt.open('x',encoding='utf8') as stream:
        json.dump(record,stream,ensure_ascii=False)
    return '首次'


def start(package,pin,actor,mode):
    with package.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=pin:
            raise ValueError('演练包与封存版本不符')
    env=os.environ.copy()
    root=Path(env['LOCALAPPDATA'])/'MEP-Manager'/'住宅强电V1.6A.1'
    if env.get('CAD4_AUTOTEST')=='1' and env.get('CAD4_TEST_HOME'):
        root=Path(env['CAD4_TEST_HOME']).absolute()
    state=prepare(root/'隔离演练',actor,mode,pin)
    env.update(CAD4_FROZEN=mode,CAD4_ACTOR=actor,CAD4_PAGE='')
    print(f'{state}演练 · {actor} · {mode} · 正式测试未运行',flush=True)
    return subprocess.call([sys.executable,'-B','-X','utf8',package.with_name('自检.py'),pin],
                           cwd=package.parent,env=env)


def choose():
    import tkinter as tk
    from tkinter import messagebox
    frame=tk.Tk()
    frame.title('住宅强电  ·  V1.6A.1  盲测准备')
    frame.configure(bg='#102632')
    selection=[]
    def label(txt,size,color='#dceff1'):
        tk.Label(frame,text=txt,font=('Microsoft YaHei UI',size),bg='#102632',fg=color,
                 justify='left').pack(anchor='w',padx=28,pady=7)
    label('盲测准备    /    正式测试未运行',17,'#5ee0ca')
    label('仅用于已授权的已知图和匿名演练。请勿选择陌生工程。',11,'#ffce88')
    label('选择自己的角色和经验配置。不同入口独立保存进度。\n首次启动检查空白环境，再次打开继续同组演练。',11)
    def select(actor,mode):
        if messagebox.askokcancel('确认演练',actor+' · '+mode+'    仅使用已授权演练图纸，经验学习已关闭。'):
            selection.extend((actor,mode))
            frame.destroy()
    for actor in ACTORS:
        row=tk.Frame(frame,bg='#102632')
        row.pack(pady=6,padx=24)
        for mode,hint in zip(MODES,('不使用经验','只读冻结经验')):
            tk.Button(row,text=f'{actor}  {mode} · {hint}',font=('Microsoft YaHei UI',11),width=23,
                      bg='#204453',fg='white',relief='flat',pady=10,
                      command=lambda a=actor,m=mode:select(a,m)).pack(side='left',padx=4)
    label('A 零确认   →   B 中文确认   →   C 逐项审核   →   D 手工补画\n逐档保留结果。正式输入和首次成绩须待另行授权。',10)
    tk.Button(frame,text='退出',command=frame.destroy,width=12).pack(pady=14)
    frame.mainloop()
    return selection


if __name__=='__main__':
    selected=choose()
    if selected:
        try:
            sys.exit(start(Path(sys.argv[1]).absolute(),sys.argv[2],*selected))
        except (ValueError,OSError) as e:
            from tkinter import messagebox
            messagebox.showerror('演练未启动',str(e))
            sys.exit(1)
