"""Reference starter: a UTF-8 text editor with explicit real-edit persistence."""
import json
import os
from pathlib import Path
import tempfile
from tkinter import filedialog
import aio_djinn
import aio_paths
import theme

NAME = "My App"


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.draft-', delete=False) as f:
            temp = Path(f.name)
            f.write(content)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def build(parent, root):
    page = theme.Frame(parent)
    bar = theme.Frame(page)
    bar.pack(fill='x', padx=16, pady=12)
    status = theme.Label(page, '', muted=True)
    status.pack(side='bottom', anchor='w', padx=16, pady=8)
    text = theme.Text(page, undo=False, wrap='word')
    text.pack(fill='both', expand=True, padx=16, pady=8)
    folder = aio_paths.session_dir(NAME)
    draft = folder / 'draft.json'
    send = aio_paths.temp_dir(NAME) / 'current.txt'
    state = {'text': '', 'original': None, 'encoding': 'utf-8'}
    past, future = [], []
    pending = False
    if draft.is_file():
        try:
            restored = json.loads(draft.read_text(encoding='utf-8'))
            if (isinstance(restored['text'], str) and restored['encoding'] in ('utf-8', 'utf-8-sig')
                    and (restored['original'] is None or isinstance(restored['original'], str))):
                state = restored
        except (OSError, ValueError, KeyError, TypeError):
            status.config(text='Could not restore the draft.')

    def render():
        text.delete('1.0', 'end')
        text.insert('1.0', state['text'])
        text.edit_modified(False)

    def flush():
        nonlocal pending
        if pending:
            try:
                atomic_write(draft, json.dumps(state, ensure_ascii=False).encode('utf-8'))
                pending = False
            except OSError as exc:
                status.config(text=f'Could not keep draft: {exc}')
        return not pending

    def changed(_event=None):
        nonlocal pending, state
        if not text.edit_modified():
            return
        text.edit_modified(False)
        value = text.get('1.0', 'end-1c')
        if value == state['text']:
            return
        past.append(state.copy())
        del past[:-100]
        future.clear()
        state = {**state, 'text': value}
        pending = True
        flush()

    def replace(value):
        nonlocal state
        changed()
        if not flush():
            return
        past.append(state.copy())
        del past[:-100]
        future.clear()
        state = value
        render()

    def history(source, dest):
        nonlocal state
        changed()
        if not flush() or not source:
            return 'break'
        dest.append(state.copy())
        state = source.pop()
        render()
        return 'break'

    def clear():
        replace({'text': '', 'original': state['original'], 'encoding': state['encoding']})

    def load(paths):
        if len(paths) != 1:
            status.config(text='Choose one .txt file.')
            return
        try:
            path = Path(paths[0]).resolve(strict=True)
            if path.suffix.lower() != '.txt' or not path.is_file():
                raise ValueError('Choose a .txt file.')
            raw = path.read_bytes()
            if b'\0' in raw:
                raise ValueError('This file contains binary data.')
            encoding = 'utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8'
            value = raw.decode(encoding)
        except (OSError, UnicodeError, ValueError) as exc:
            status.config(text=f'Could not open: {exc}')
            return
        replace({'text': value, 'original': str(path), 'encoding': encoding})

    def open_file():
        path = filedialog.askopenfilename(parent=root, filetypes=[('Text', '*.txt')])
        if path:
            load([path])

    def save():
        changed()
        name = filedialog.asksaveasfilename(parent=root, defaultextension='.txt',
                                            filetypes=[('Text', '*.txt')])
        if not name:
            return
        try:
            path = Path(name).resolve()
            if path.suffix.lower() != '.txt':
                raise ValueError('Save as a .txt file.')
            originals = [s['original'] for s in [state, *past, *future] if s['original']]
            if draft.parent.resolve() in path.parents or send.parent.resolve() in path.parents:
                raise ValueError('Choose a location outside the draft and send files.')
            for original in originals:
                p = Path(original)
                if path == p.resolve() or (path.exists() and p.exists() and path.samefile(p)):
                    raise ValueError('Choose a different name to protect the original.')
            atomic_write(path, state['text'].encode(state['encoding']))
            status.config(text=f'Saved {path.name}')
        except (OSError, ValueError) as exc:
            status.config(text=f'Could not save: {exc}')

    def copy_to_send():
        changed()
        if not state['text']:
            return []
        try:
            atomic_write(send, state['text'].encode(state['encoding']))
            return [str(send)]
        except OSError as exc:
            status.config(text=f'Could not prepare file: {exc}')
            return []

    for label, command in [('Open', open_file), ('Undo', lambda: history(past, future)),
                           ('Redo', lambda: history(future, past)), ('Clear', clear), ('Save as', save)]:
        theme.Button(bar, label, command).pack(side='left', padx=(0, 8))
    aio_djinn.send_button(bar, copy_to_send).pack(side='left')
    render()
    text.bind('<<Modified>>', changed, add='+')
    text.bind('<<Undo>>', lambda e: history(past, future))
    text.bind('<<Redo>>', lambda e: history(future, past))
    text.bind('<Control-z>', lambda e: history(past, future))
    text.bind('<Control-y>', lambda e: history(future, past))
    theme.enable_drop(root, [page], load)
    page.load = load

    def stop():
        changed()
        flush()

    return page, stop


def receive(page, paths):
    page.load(paths)
