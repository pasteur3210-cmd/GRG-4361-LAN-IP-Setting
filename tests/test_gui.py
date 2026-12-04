import tkinter as tk
import pytest
import main


def test_gui_startup(tmp_path, monkeypatch):
    try:
        root=tk.Tk()
    except tk.TclError as exc:
        pytest.skip('Tk display unavailable: '+str(exc))
    monkeypatch.setattr(main,'RECORDS',tmp_path)
    monkeypatch.setattr(main.tk,'Tk',lambda:root)
    captured=[]
    def check():
        root.update_idletasks()
        captured.extend([root.title(),root.winfo_width()])
        if getattr(root,'_poll_after',None):
            root.after_cancel(root._poll_after)
        root.destroy()
    root.after(100,check)
    main.main()
    assert '1.0.5' in captured[0]
    assert captured[1]>=860
