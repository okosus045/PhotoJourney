"""Native desktop photo family browser; no file changes."""
from __future__ import annotations

from pathlib import Path
from queue import Queue, Empty
from threading import Thread, Event
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageOps, ImageTk
from photojourney import scan, export_report, MAX_PIXELS, _is_link, ScanCancelled

BG = '#14191f'
PANEL = '#202730'
SELECT = '#244d49'
TEXT = '#e4e9ec'
MUTED = '#9babb4'
ACCENT = '#77d7b8'
FONT = ('Segoe UI', 10)


def launch(initial=None):
    try:
        win = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError(str(exc)) from exc
    win.title('PhotoJourney — Photo families')
    win.configure(bg=BG)
    win.geometry('1240x740')
    win.minsize(860, 560)
    style = ttk.Style(win)
    style.theme_use('clam')
    style.configure('.', background=BG, foreground=TEXT, font=FONT, borderwidth=0)
    style.configure('TFrame', background=BG)
    style.configure('TLabel', background=BG, foreground=TEXT)
    style.configure('Muted.TLabel', foreground=MUTED)
    style.configure('Accent.TLabel', foreground=ACCENT)
    style.configure('TButton', background=PANEL, foreground=TEXT, padding=(12, 8), borderwidth=1, bordercolor='#35404b')
    style.map('TButton', background=[('active', '#31434a'), ('disabled', '#20242b')], foreground=[('disabled', '#6d7c87')])
    style.configure('Primary.TButton', background='#236b58', foreground='#fff')
    style.map('Primary.TButton', background=[('active','#307e68'), ('disabled','#20242b')])
    style.configure('TEntry', fieldbackground=PANEL, foreground=TEXT, insertcolor=TEXT, padding=8, bordercolor='#35404b')
    style.configure('Treeview', background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=32, borderwidth=0, font=FONT)
    style.configure('Treeview.Heading', background=BG, foreground=MUTED, font=('Segoe UI', 9, 'bold'), padding=7)
    style.map('Treeview', background=[('selected', SELECT)], foreground=[('selected', TEXT)])
    style.configure('TScrollbar', background='#39434e', troughcolor=BG, arrowcolor=MUTED)
    style.configure('Horizontal.TProgressbar', troughcolor=PANEL, background=ACCENT, borderwidth=0)
    outer = ttk.Frame(win, padding=20)
    outer.pack(fill='both', expand=True)
    outer.columnconfigure(0, weight=1)
    outer.rowconfigure(3, weight=1)
    head = ttk.Frame(outer)
    head.grid(row=0, column=0, sticky='ew')
    ttk.Label(head, text='PhotoJourney', font=('Segoe UI', 25, 'bold')).pack(side='left')
    ttk.Label(head, text='LOCAL  /  READ ONLY', style='Accent.TLabel', font=('Segoe UI', 10, 'bold')).pack(side='right')
    ttk.Label(outer, text='Find related photos. Compare details. Keep the highest-quality copy.', style='Muted.TLabel').grid(row=1, column=0, sticky='w', pady=(0, 15))
    tools = ttk.Frame(outer)
    tools.grid(row=2, column=0, sticky='ew', pady=(0, 14))
    tools.columnconfigure(0, weight=1)
    folder = tk.StringVar(value=str(initial or ''))
    entry = ttk.Entry(tools, textvariable=folder)
    entry.grid(row=0, column=0, sticky='ew', padx=(0, 6))
    def choose():
        value = filedialog.askdirectory()
        if value:
            folder.set(value)
    choose_btn = ttk.Button(tools, text='Choose folder…', command=choose)
    choose_btn.grid(row=0, column=1, padx=4)
    body = ttk.Panedwindow(outer, orient='horizontal')
    body.grid(row=3, column=0, sticky='nsew')
    left = ttk.Frame(body)
    right = ttk.Frame(body, padding=(15, 0, 0, 0))
    left.columnconfigure(0, weight=1)
    left.rowconfigure(1, weight=1)
    body.add(left, weight=1)
    body.add(right, weight=2)
    ttk.Label(left, text='PHOTO FAMILIES', style='Muted.TLabel', font=('Segoe UI', 10, 'bold')).grid(row=0, column=0, sticky='w', pady=(0,5))
    tree = ttk.Treeview(left, columns=('dimensions',), show='tree headings', selectmode='browse')
    tree.heading('#0', text='Family / file')
    tree.heading('dimensions', text='Dimensions')
    tree.column('#0', width=290, minwidth=160)
    tree.column('dimensions', width=112, minwidth=100)
    tree.grid(row=1, column=0, sticky='nsew')
    scroll = ttk.Scrollbar(left, orient='vertical', command=tree.yview)
    scroll.grid(row=1, column=1, sticky='ns')
    tree.configure(yscrollcommand=scroll.set)
    tree.tag_configure('keep', foreground=ACCENT)
    right.columnconfigure(0, weight=1, uniform='compare')
    right.columnconfigure(1, weight=1, uniform='compare')
    right.rowconfigure(1, weight=1)
    current_header = ttk.Label(right, text='SELECTED', style='Muted.TLabel', font=('Segoe UI', 10, 'bold'))
    current_header.grid(row=0, column=0, sticky='w', pady=(0,8))
    keep_header = ttk.Label(right, text='SUGGESTED KEEP', style='Accent.TLabel', font=('Segoe UI', 10, 'bold'))
    keep_header.grid(row=0, column=1, sticky='w', pady=(0,8), padx=(8,0))
    canvases = [tk.Canvas(right, width=200, height=100, background=PANEL, highlightthickness=0) for _ in range(2)]
    for i, canvas in enumerate(canvases):
        canvas.grid(row=1, column=i, sticky='nsew', padx=((8,0) if i else (0,0)))
    descriptions = [ttk.Label(right, text='Choose a photo', wraplength=260, justify='left') for _ in range(2)]
    for i, label in enumerate(descriptions):
        label.grid(row=2, column=i, sticky='new', pady=(10,0), padx=((8,0) if i else (0,0)))
    ttk.Label(right, text='Suggested keep is based on resolution and metadata, not proven ancestry.\nReview the original files visually before making any decisions.', style='Muted.TLabel', wraplength=480, justify='left').grid(row=3, column=0, columnspan=2, sticky='ew', pady=(12,0))
    footer = ttk.Frame(outer)
    footer.grid(row=4, column=0, sticky='ew', pady=(12,0))
    footer.columnconfigure(0, weight=1)
    status = tk.StringVar(value='Choose a folder. Photos are never moved or deleted.')
    ttk.Label(footer, textvariable=status).grid(row=0, column=0, sticky='w')
    bar = ttk.Progressbar(footer, mode='indeterminate', length=170)
    bar.grid(row=0, column=1, sticky='e')
    queue = Queue()
    stop = Event()
    state = {'report': None, 'root': None, 'items': {}, 'images': [None,None]}

    def show(canvas, label, photo, index):
        canvas.delete('all')
        state['images'][index] = None
        if photo is None:
            label.configure(text='Select a photo from a group')
            canvas.create_text(canvas.winfo_width()//2, canvas.winfo_height()//2, text='No photo selected', fill=MUTED, font=FONT)
            return
        label.configure(text=f"{photo['path']}\n{photo['width']} × {photo['height']}  •  {photo['format']}  •  {photo['size']:,} bytes")
        try:
            root = state['root']
            target = root / photo['path']
            if not target.resolve().is_relative_to(root.resolve()) or _is_link(target):
                raise ValueError('Path changed since scan')
            with Image.open(target) as src:
                if src.width * src.height > MAX_PIXELS:
                    raise ValueError('Image above preview pixel limit')
                im = ImageOps.exif_transpose(src).convert('RGB')
                im.thumbnail((max(canvas.winfo_width() - 24, 100), max(canvas.winfo_height() - 24, 100)), Image.Resampling.LANCZOS)
                state['images'][index] = ImageTk.PhotoImage(im)
            canvas.create_image(canvas.winfo_width() // 2, canvas.winfo_height() // 2, image=state['images'][index])
        except (OSError, ValueError, Image.DecompressionBombError) as err:
            canvas.create_text(20, 20, anchor='nw', text=f'Preview unavailable: {err}', fill=TEXT, width=max(100,canvas.winfo_width()-40))

    def select(_=None):
        selected = tree.selection()
        detail = state['items'].get(selected[0]) if selected else None
        photo, keep = detail if detail else (None,None)
        for i, item in enumerate((photo, keep)):
            show(canvases[i], descriptions[i], item, i)
    tree.bind('<<TreeviewSelect>>', select)
    resize_id = [None]
    def redraw():
        resize_id[0] = None
        select()
    def resized(_):
        if resize_id[0] is not None:
            win.after_cancel(resize_id[0])
        resize_id[0] = win.after(180, redraw)
    for canvas in canvases:
        canvas.bind('<Configure>', resized)

    def report_save():
        if not state['report']:
            return
        file = filedialog.asksaveasfilename(defaultextension='.json', filetypes=[('JSON report', '*.json')])
        if file:
            try:
                export_report(Path(file), state['report'])
                status.set('Report saved. Photos unchanged.')
            except OSError as err:
                messagebox.showerror('Report not saved', str(err))

    def worker(root):
        try:
            report = scan(root, progress=lambda n: queue.put(('progress', n)) if n<3 or n%10==0 else None, cancel=stop.is_set)
            queue.put(('done', report, root))
        except ScanCancelled:
            queue.put(('canceled',))
        except Exception as err:
            queue.put(('error', str(err)))

    def start():
        if not folder.get().strip():
            messagebox.showwarning('Choose folder', 'Select a photo folder first.')
            return
        stop.clear()
        for button in (run, save, choose_btn, entry):
            button.configure(state='disabled')
        cancel.configure(state='normal')
        status.set('Scanning locally…')
        bar.start(16)
        Thread(target=worker, args=(Path(folder.get()).expanduser().absolute(),), daemon=True).start()
        win.after(80, poll)

    def request_cancel():
        stop.set()
        cancel.configure(state='disabled')
        status.set('Stopping after current operation…')

    def finish():
        for button in (run, choose_btn, entry):
            button.configure(state='normal')
        cancel.configure(state='disabled')
        if state['report'] is not None:
            save.configure(state='normal')
        bar.stop()

    def poll():
        try:
            while True:
                item = queue.get_nowait()
                if item[0] == 'progress':
                    if not stop.is_set():
                        status.set(f'Scanning: {item[1]} image files…')
                elif item[0] == 'error':
                    status.set('Scan failed')
                    messagebox.showerror('Scan failed', item[1])
                    finish()
                    return
                elif item[0] == 'canceled':
                    status.set('Scan canceled. Previous results preserved. Photos unchanged.')
                    finish()
                    return
                elif item[0] == 'done':
                    report, root = item[1:]
                    state.update(report=report, root=root, items={})
                    for old in tree.get_children():
                        tree.delete(old)
                    select()
                    for number, group in enumerate(report['groups'], 1):
                        parent = tree.insert('', 'end', text=f"Family {number} • {len(group['photos'])} files", open=True)
                        keep = group['photos'][0]
                        for photo in group['photos']:
                            suggested = photo['path'] == group['suggested_keep']
                            id_ = tree.insert(parent, 'end', text=('★ ' if suggested else '') + photo['path'],
                                              values=(f"{photo['width']}×{photo['height']}",), tags=('keep',) if suggested else ())
                            state['items'][id_] = (photo, keep)
                    status.set(f"Scanned {report['scanned']}  •  {len(report['groups'])} families  •  {len(report['skipped'])} skipped")
                    finish()
                    if tree.get_children():
                        first = tree.get_children(tree.get_children()[0])[0]
                        tree.selection_set(first)
                        tree.focus(first)
                    return
        except Empty:
            pass
        win.after(80, poll)

    run = ttk.Button(tools, text='Scan photos', command=start, style='Primary.TButton')
    run.grid(row=0, column=2, padx=4)
    cancel = ttk.Button(tools, text='Cancel', command=request_cancel, state='disabled')
    cancel.grid(row=0, column=3, padx=4)
    save = ttk.Button(tools, text='Save report…', command=report_save, state='disabled')
    save.grid(row=0, column=4, padx=(4, 0))
    win.protocol('WM_DELETE_WINDOW', lambda: (stop.set(), win.destroy()))
    win.after(100, select)
    win.mainloop()
    return 0


if __name__ == '__main__':
    launch()
