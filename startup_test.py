"""Run only trusted apps. Temporary paths isolate ordinary data, not arbitrary code."""
import sys
import tempfile
import shutil
from pathlib import Path
import traceback
import zipfile


def main():
    archive = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix='djinn-test-') as temp:
        base = Path(temp)
        system = base / 'Files/AIO/System'
        shutil.copytree(Path(__file__).with_name('Reference'), system)
        sys.path.insert(0, str(system))
        try:
            import tkinter as tk
            import theme
            import aio_djinn
            info = aio_djinn.inspect(archive)
            ident = aio_djinn.app_id(info['name'])
            folder = aio_djinn.APPS / ident
            folder.mkdir(parents=True)
            with zipfile.ZipFile(archive) as z:
                z.extractall(folder)
            try:
                root = tk.Tk()
            except tk.TclError as exc:
                print(f'STARTUP NOT TESTED: {exc}')
                return 2
            theme.init(root)
            errors = []
            def callback_error(*args):
                errors.append(''.join(traceback.format_exception(*args)))
            root.report_callback_exception = callback_error
            root.geometry('1000x700')
            def wait(ms):
                root.after(ms, root.quit)
                root.mainloop()
            try:
                key = aio_djinn.PREFIX + ident
                aio_djinn.CURRENT = key
                module = aio_djinn.load(key)
                for _ in range(2):
                    host = theme.Frame(root)
                    host.pack(fill='both', expand=True)
                    result = module.build(host, root)
                    page, cleanup = result if isinstance(result, tuple) else (result, None)
                    if not isinstance(page, tk.Widget) or page.master is not host:
                        raise TypeError('build must return a page inside parent')
                    page.pack(fill='both', expand=True)
                    wait(400)
                    if cleanup is not None:
                        cleanup()
                    host.destroy()
                    wait(200)
                    if errors:
                        raise RuntimeError('\n'.join(errors))
            finally:
                root.destroy()
            print('STARTUP PASS: open, mainloop, close, reopen, close. Other behaviors NOT TESTED.')
            return 0
        except ImportError as exc:
            print(f'STARTUP NOT TESTED: missing dependency: {exc}')
            return 2
        except Exception:
            traceback.print_exc()
            return 1

if __name__ == '__main__':
    raise SystemExit(main())
