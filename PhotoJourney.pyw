"""Windows desktop launcher (requires installed Python and Pillow)."""
if __name__ == '__main__':
    try:
        from photojourney_gui import launch
        launch()
    except ImportError as exc:
        from tkinter import Tk, messagebox
        window = Tk()
        window.withdraw()
        messagebox.showerror('PhotoJourney', f'Could not start: {exc}\nInstall requirements.txt first.')
        window.destroy()
