import tkinter as tk
from tkinter import ttk

from constants import DAYS_OF_WEEK
from status_pipeline import get_status_fg


def build_menubar(app, themes):
    menubar = tk.Menu(app.root)
    edit_menu = tk.Menu(menubar, tearoff=0, font=("Malgun Gothic", 12))
    edit_menu.add_checkbutton(
        label="수동 모드",
        variable=app.manual_mode_var,
        command=app.toggle_manual_mode,
    )
    menubar.add_cascade(label="편집", menu=edit_menu)

    view_menu = tk.Menu(menubar, tearoff=0, font=("Malgun Gothic", 12))
    view_menu.add_command(label="주간 근태 통계", command=app.open_stats_window)
    menubar.add_cascade(label="보기", menu=view_menu)

    settings_menu = tk.Menu(menubar, tearoff=0, font=("Malgun Gothic", 12))
    settings_menu.add_command(label="휴가 관리", command=app.open_vacation_window)
    settings_menu.add_separator()
    settings_menu.add_command(label="CSV 내보내기", command=app.export_csv)
    settings_menu.add_command(label="CSV 가져오기", command=app.import_csv)
    settings_menu.add_separator()
    theme_menu = tk.Menu(settings_menu, tearoff=0, font=("Malgun Gothic", 12))
    for theme_name in themes:
        theme_menu.add_radiobutton(
            label=theme_name,
            value=theme_name,
            variable=app.theme_var,
            command=lambda n=theme_name: app.apply_theme(n),
        )
    settings_menu.add_cascade(label="테마", menu=theme_menu)
    menubar.add_cascade(label="설정", menu=settings_menu)
    app.root.config(menu=menubar)


def configure_style(bg, card, border, accent, text, hdr_fg, muted):
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("TFrame", background=card)
    style.configure(
        "TMenubutton",
        background=bg,
        foreground=text,
        relief="flat",
        font=("Malgun Gothic", 12),
        padding=(4, 2),
    )
    style.map(
        "TMenubutton",
        background=[("active", accent)],
        foreground=[("active", "white")],
    )
    style.configure(
        "Work.Horizontal.TProgressbar",
        troughcolor=border,
        background=accent,
        thickness=8,
        borderwidth=0,
    )
    style.configure(
        "TSpinbox",
        fieldbackground=card,
        foreground=text,
        background=bg,
        arrowcolor=text,
        selectbackground=accent,
        selectforeground=hdr_fg,
        insertcolor=text,
    )
    style.map(
        "TSpinbox",
        fieldbackground=[("disabled", bg)],
        foreground=[("disabled", muted)],
    )


def build_banner(app, hdr_bg, hdr_fg):
    banner = tk.Frame(app.root, bg=hdr_bg, pady=6)
    banner.pack(fill="x")
    app.banner_title_var = tk.StringVar()
    app._update_banner_title()
    tk.Label(
        banner,
        textvariable=app.banner_title_var,
        font=("Malgun Gothic", 17, "bold"),
        fg=hdr_fg,
        bg=hdr_bg,
    ).pack()


def _configure_table_columns(frame):
    frame.columnconfigure(0, minsize=70)
    frame.columnconfigure(1, minsize=130)
    frame.columnconfigure(2, minsize=130)
    frame.columnconfigure(3, minsize=70)
    frame.columnconfigure(4, weight=1)
    frame.columnconfigure(5, minsize=65)
    frame.columnconfigure(6, minsize=30)


def build_table(app, card, card_bg, border, today_color, row_colors, today_idx, accent, text, green):
    tbl = tk.Frame(card, bg=card_bg)
    tbl.pack(fill="x", pady=(4, 0))

    hdr = tk.Frame(tbl, bg=card_bg)
    hdr.pack(fill="x")
    _configure_table_columns(hdr)
    for col, label in enumerate(["요일", "출근 시간", "퇴근 시간", "휴가(h)", "근무 시간", "상태"]):
        tk.Label(
            hdr,
            text=label,
            font=("Malgun Gothic", 12, "bold"),
            fg=app._theme_muted,
            bg=card_bg,
            anchor="w",
        ).grid(row=0, column=col, padx=8, pady=(0, 2), sticky="ew")
    tk.Frame(tbl, bg=border, height=1).pack(fill="x", pady=(0, 1))

    for i, day in enumerate(DAYS_OF_WEEK):
        rbg = today_color if today_idx == i else row_colors[i % 2]
        app.data_vars[i] = {
            "start": tk.StringVar(value=""),
            "end": tk.StringVar(value=""),
            "adj": tk.StringVar(value="0"),
            "work": tk.StringVar(value=""),
        }
        row_fr = tk.Frame(tbl, bg=rbg)
        row_fr.pack(fill="x")
        _configure_table_columns(row_fr)

        is_today = today_idx == i
        day_cell = tk.Frame(row_fr, bg=rbg)
        day_cell.grid(row=0, column=0, padx=(4, 0), pady=5, sticky="ew")
        tk.Label(
            day_cell,
            text=day,
            font=("Malgun Gothic", 13, "bold" if is_today else "normal"),
            fg=accent if is_today else text,
            bg=rbg,
            anchor="center",
        ).pack(side="left", padx=(4, 0))

        sc = tk.Frame(row_fr, bg=rbg)
        sc.grid(row=0, column=1, sticky="ew")
        ec = tk.Frame(row_fr, bg=rbg)
        ec.grid(row=0, column=2, sticky="ew")
        xc = tk.Frame(row_fr, bg=rbg)
        xc.grid(row=0, column=6, sticky="ew")

        status_om = tk.OptionMenu(
            row_fr,
            app.day_off_display_vars[i],
            *["평일", "휴가", "휴일"],
            command=lambda val, idx=i: app._on_status_change(idx),
        )
        status_om.config(
            font=("Malgun Gothic", 10, "bold"),
            width=4,
            relief="flat",
            bd=0,
            bg=rbg,
            fg=get_status_fg(app.day_off_vars[i].get()),
            activebackground=accent,
            activeforeground="white",
            highlightthickness=0,
        )
        status_om["menu"].config(font=("Malgun Gothic", 10), bg=card_bg)
        status_om.grid(row=0, column=5, padx=4, pady=4, sticky="ew")

        app.ui_containers[i] = {
            "start": sc,
            "end": ec,
            "x_btn": xc,
            "bg": rbg,
            "row": row_fr,
            "status_om": status_om,
            "day_cell": day_cell,
        }

        adj_options = [str(v) for v in range(-1, 13)]
        adj_om = tk.OptionMenu(
            row_fr,
            app.data_vars[i]["adj"],
            *adj_options,
            command=lambda _: app.calculate_all(),
        )
        adj_om.config(
            width=2,
            relief="flat",
            bd=0,
            bg=rbg,
            fg=text,
            activebackground=accent,
            activeforeground="white",
            highlightthickness=0,
        )
        adj_om["menu"].config(font=("Malgun Gothic", 10), bg=card_bg)
        adj_om.grid(row=0, column=3, padx=8, pady=5)

        work_lbl = tk.Label(
            row_fr,
            textvariable=app.data_vars[i]["work"],
            font=("Malgun Gothic", 13, "bold"),
            fg=green,
            bg=rbg,
            anchor="center",
        )
        work_lbl.grid(row=0, column=4, padx=8, pady=5, sticky="ew")
        app.ui_containers[i]["work_lbl"] = work_lbl

    tk.Frame(card, bg=border, height=1).pack(fill="x", pady=(6, 0))


def build_footer(app, card, card_bg, muted, accent):
    footer = tk.Frame(card, bg=card_bg)
    footer.pack(fill="both", expand=True)
    inner = tk.Frame(footer, bg=card_bg)
    inner.place(relx=0.5, rely=0.5, anchor="center")

    app.progress_var = tk.DoubleVar(value=0)
    pb_frame = tk.Frame(inner, bg=card_bg)
    pb_frame.pack(pady=(0, 4))
    tk.Label(
        pb_frame,
        text="주간 달성률",
        font=("Malgun Gothic", 12),
        fg=muted,
        bg=card_bg,
    ).pack(side="left", padx=(0, 8))
    app.progress_bar = ttk.Progressbar(
        pb_frame,
        variable=app.progress_var,
        maximum=100,
        length=260,
        style="Work.Horizontal.TProgressbar",
    )
    app.progress_bar.pack(side="left")
    app.progress_pct_lbl = tk.Label(
        pb_frame,
        text="0 %",
        font=("Malgun Gothic", 12, "bold"),
        fg=accent,
        bg=card_bg,
        width=5,
    )
    app.progress_pct_lbl.pack(side="left", padx=(6, 0))

    tot_frame = tk.Frame(inner, bg=card_bg)
    tot_frame.pack()
    tk.Label(
        tot_frame,
        text="이번 주 총 근무  ",
        font=("Malgun Gothic", 13),
        fg=muted,
        bg=card_bg,
    ).pack(side="left")
    tk.Label(
        tot_frame,
        textvariable=app.total_work_var,
        font=("Malgun Gothic", 26, "bold"),
        fg=accent,
        bg=card_bg,
    ).pack(side="left")
    tk.Label(
        tot_frame,
        text="  / 40:00",
        font=("Malgun Gothic", 13),
        fg=muted,
        bg=card_bg,
    ).pack(side="left")
