# ============================================================
# CRYSTAL / ARMATECH ASSOCIATES
# SALES REGISTER WINDOW
#
# Lists every quotation / proforma, totals per customer and
# ranks products by units sold.
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import date

from ui.crystal import theme as T
from ui.crystal import widgets as W

try:
    from app.services.sales_register_service import (
        build_sales_register,
        export_csv,
        export_pdf,
        DOC_TYPES,
    )
except Exception:
    build_sales_register = None
    export_csv = None
    export_pdf = None
    DOC_TYPES = ("All", "Quotation", "Proforma")


def _money(v):
    try:
        return f"₹ {float(v):,.2f}"
    except Exception:
        return "₹ 0.00"


def _qty(v):
    try:
        return str(int(v)) if float(v).is_integer() else f"{float(v):g}"
    except Exception:
        return "0"


class SalesRegisterWindow(tk.Toplevel):

    def __init__(self, parent):
        super().__init__(parent)

        self.title("CRYSTAL | Sales Register")
        self.geometry("1240x800")
        self.minsize(1080, 680)
        self.configure(bg=T.BG)
        W.set_window_icon(self)

        self.transient(parent)
        self.grab_set()

        self.from_var = tk.StringVar()
        self.to_var = tk.StringVar()
        self.type_var = tk.StringVar(value="All")
        self.search_var = tk.StringVar()
        self._active_tab = "register"
        self._tables = {}
        self._empty_notes = {}
        self._tab_widgets = {}

        W.apply_ttk_theme(self)
        self._build_interface()
        self._reload()

        self.bind("<Escape>", lambda _e: self.destroy())

    # --------------------------------------------------------
    # UI BUILD
    # --------------------------------------------------------

    def _build_interface(self):
        header = W.PageHeader(
            self, title="Sales Register",
            subtitle="Every quotation and proforma — customer-wise and product-wise",
            meta="—", padx=24,
        )
        header.pack(fill="x")
        self.meta_label = header.meta_label

        # ---- filters ----
        filt = tk.Frame(
            self, bg=T.SURFACE,
            highlightbackground=T.BORDER, highlightthickness=1,
        )
        filt.pack(fill="x", padx=24, pady=(12, 10))
        row = tk.Frame(filt, bg=T.SURFACE)
        row.pack(fill="x", padx=12, pady=9)

        def _label(text, pad=(0, 5)):
            tk.Label(row, text=text.upper(), bg=T.SURFACE,
                     fg=T.TEXT_MUTED, font=T.FONT_LABEL).pack(
                side="left", padx=pad)

        _label("From")
        W.SearchEntry(
            row, textvariable=self.from_var, width=10,
            placeholder="dd-mm-yyyy", show_icon=False,
        ).pack(side="left")

        _label("To", (8, 5))
        W.SearchEntry(
            row, textvariable=self.to_var, width=10,
            placeholder="dd-mm-yyyy", show_icon=False,
        ).pack(side="left")

        _label("Type", (12, 5))
        type_cb = ttk.Combobox(
            row, textvariable=self.type_var, values=list(DOC_TYPES),
            state="readonly", width=11, font=T.FONT_SMALL,
        )
        type_cb.pack(side="left", ipady=4)
        type_cb.bind("<<ComboboxSelected>>", lambda _e: self._reload())

        search = W.SearchEntry(
            row, textvariable=self.search_var, width=26,
            placeholder="Customer, number or product…",
            on_submit=self._reload,
        )
        search.pack(side="left", padx=(12, 0))

        W.PrimaryButton(
            row, "Apply", self._reload, padx=12, pady=7,
        ).pack(side="left", padx=(10, 0))
        W.GhostButton(
            row, "Reset", self._reset, padx=11, pady=7,
        ).pack(side="left", padx=(6, 0))

        # ---- bottom bar ----
        abar = tk.Frame(
            self, bg=T.SURFACE,
            highlightbackground=T.BORDER, highlightthickness=1,
        )
        abar.pack(side="bottom", fill="x")
        W.GhostButton(
            abar, "Close", self.destroy, padx=18, pady=7,
        ).pack(side="right", padx=22, pady=12)
        W.GhostButton(
            abar, "Export CSV", self._export_csv, padx=14, pady=7,
        ).pack(side="right", padx=(0, 10), pady=12)
        W.GhostButton(
            abar, "Export PDF", self._export_pdf, padx=14, pady=7,
        ).pack(side="right", pady=12)

        # ---- KPI card ----
        kpi = tk.Frame(
            self, bg=T.SURFACE,
            highlightbackground=T.BORDER, highlightthickness=1,
        )
        kpi.pack(fill="x", padx=24, pady=(0, 10))
        grid = tk.Frame(kpi, bg=T.SURFACE)
        grid.pack(fill="x", padx=18, pady=(12, 12))
        for col in range(4):
            grid.columnconfigure(col, weight=1, uniform="stat")

        self.lbl_docs = self._stat_cell(grid, "Documents", "0", 0)
        self.lbl_value = self._stat_cell(grid, "Sales value", "₹ 0.00", 1)
        self.lbl_customers = self._stat_cell(grid, "Customers", "0", 2)
        self.lbl_units = self._stat_cell(grid, "Units sold", "0", 3)

        # ---- tabs + tables ----
        card = tk.Frame(
            self, bg=T.SURFACE,
            highlightbackground=T.BORDER, highlightthickness=1,
        )
        card.pack(fill="both", expand=True, padx=24, pady=(0, 10))

        tabbar = tk.Frame(card, bg=T.SURFACE)
        tabbar.pack(fill="x", padx=14, pady=(6, 0))

        self._tables["register"] = self._make_table(card, (
            ("date", "Date", 92, "w", False),
            ("number", "Number", 155, "w", False),
            ("type", "Type", 92, "w", False),
            ("customer", "Customer", 260, "w", True),
            ("lines", "Lines", 60, "e", False),
            ("qty", "Qty", 60, "e", False),
            ("value", "Value", 130, "e", False),
            ("status", "Status", 100, "w", False),
        ))
        self._tables["customer"] = self._make_table(card, (
            ("name", "Customer", 300, "w", True),
            ("docs", "Documents", 100, "e", False),
            ("qty", "Units", 90, "e", False),
            ("value", "Value", 150, "e", False),
            ("share", "Share", 90, "e", False),
        ))
        self._tables["product"] = self._make_table(card, (
            ("name", "Product / Model", 300, "w", True),
            ("qty", "Units sold", 100, "e", False),
            ("docs", "Documents", 100, "e", False),
            ("value", "Value (excl. GST)", 150, "e", False),
            ("share", "Share", 90, "e", False),
        ))

        self._tab(card, tabbar, "register", "Register")
        self._tab(card, tabbar, "customer", "By customer")
        self._tab(card, tabbar, "product", "By product (units sold)")

        self._set_tab("register")

    def _stat_cell(self, parent, label, value, col):
        cell = tk.Frame(parent, bg=T.SURFACE)
        cell.grid(row=0, column=col, sticky="w", padx=(0, 24))
        tk.Label(
            cell, text=label.upper(), bg=T.SURFACE, fg=T.TEXT_MUTED,
            font=T.FONT_LABEL, anchor="w",
        ).pack(anchor="w")
        val = tk.Label(
            cell, text=value, bg=T.SURFACE, fg=T.TEXT,
            font=T.FONT_H1, anchor="w",
        )
        val.pack(anchor="w")
        return val

    def _make_table(self, card, columns):
        frame = tk.Frame(card, bg=T.SURFACE)
        cols = tuple(c[0] for c in columns)
        tree = ttk.Treeview(frame, columns=cols, show="headings")
        for key, title, width, anchor, stretch in columns:
            tree.heading(key, text=title, anchor=anchor)
            tree.column(key, width=width, anchor=anchor, stretch=stretch)
        tree.tag_configure("evenrow", background=T.SURFACE_ALT)
        tree.tag_configure("oddrow", background=T.SURFACE)
        tree.tag_configure("best", background=T.ACCENT_TINT,
                           font=T.FONT_BODY_B)

        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y", padx=(0, 2), pady=(0, 6))
        tree.pack(side="left", fill="both", expand=True, padx=2, pady=(0, 6))

        note = tk.Label(
            frame, text="No documents in this period.",
            bg=T.SURFACE, fg=T.TEXT_FAINT, font=T.FONT_SMALL,
        )
        return {"frame": frame, "tree": tree, "note": note}

    def _tab(self, card, tabbar, key, label):
        wrap = tk.Frame(tabbar, bg=T.SURFACE, cursor="hand2")
        wrap.pack(side="left", padx=(0, 6))
        text = tk.Label(wrap, text=label, bg=T.SURFACE, fg=T.TEXT_MUTED,
                        font=T.FONT_BODY_B, cursor="hand2")
        text.pack(padx=10, pady=(8, 6))
        bar = tk.Frame(wrap, bg=T.SURFACE, height=3)
        bar.pack(fill="x")
        for widget in (wrap, text):
            widget.bind("<Button-1>", lambda _e, k=key: self._set_tab(k))
        self._tab_widgets[key] = (text, bar)

    def _set_tab(self, key):
        self._active_tab = key
        for tab_key, (text, bar) in self._tab_widgets.items():
            active = tab_key == key
            text.configure(fg=T.ACCENT if active else T.TEXT_MUTED)
            bar.configure(bg=T.ACCENT if active else T.SURFACE)
        for tab_key, table in self._tables.items():
            if tab_key == key:
                table["frame"].pack(fill="both", expand=True, padx=10)
            else:
                table["frame"].pack_forget()

    def _toggle_note(self, table, visible):
        note = table["note"]
        if visible:
            note.place(relx=0.5, rely=0.88, anchor="center")
            note.lift()
        else:
            note.place_forget()

    # --------------------------------------------------------
    # DATA
    # --------------------------------------------------------

    def _parse_optional(self, text):
        text = (text or "").strip()
        if not text:
            return None
        from datetime import datetime
        for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                pass
        return None

    def _reset(self):
        self.from_var.set("")
        self.to_var.set("")
        self.type_var.set("All")
        self.search_var.set("")
        self._reload()

    def _reload(self):
        if build_sales_register is None:
            messagebox.showerror(
                "Sales Register", "Register service unavailable.", parent=self)
            return

        from_d = self._parse_optional(self.from_var.get())
        to_d = self._parse_optional(self.to_var.get())
        if self.from_var.get().strip() and from_d is None:
            messagebox.showwarning(
                "Sales Register",
                "The From date is not valid. Use dd-mm-yyyy.",
                parent=self)
            return
        if self.to_var.get().strip() and to_d is None:
            messagebox.showwarning(
                "Sales Register",
                "The To date is not valid. Use dd-mm-yyyy.",
                parent=self)
            return

        try:
            data = build_sales_register(
                from_date=from_d, to_date=to_d,
                doc_type=self.type_var.get(),
                search=self.search_var.get(),
            )
        except Exception as e:
            messagebox.showerror(
                "Sales Register", f"Could not load the register:\n{e}",
                parent=self)
            return

        try:
            if self.meta_label is not None:
                if from_d or to_d:
                    label = (f"{from_d.strftime('%d-%m-%Y') if from_d else 'start'}"
                             f" → "
                             f"{to_d.strftime('%d-%m-%Y') if to_d else 'today'}")
                else:
                    label = "All time"
                self.meta_label.configure(text=label)
        except Exception:
            pass

        totals = data["totals"]
        self.lbl_docs.configure(text=str(totals["documents"]))
        self.lbl_value.configure(text=_money(totals["value"]))
        self.lbl_customers.configure(text=str(totals["customers"]))
        self.lbl_units.configure(text=_qty(totals["units"]))

        # register
        tree = self._tables["register"]["tree"]
        tree.delete(*tree.get_children())
        for i, r in enumerate(data["rows"]):
            tree.insert("", "end", values=(
                r["date"], r["number"], r["type"], r["customer"],
                str(r["items"]), _qty(r["units"]), _money(r["value"]),
                r["status"],
            ), tags=("evenrow" if i % 2 == 0 else "oddrow",))
        self._toggle_note(self._tables["register"], not data["rows"])

        # by customer
        tree = self._tables["customer"]["tree"]
        tree.delete(*tree.get_children())
        for i, c in enumerate(data["by_customer"]):
            tree.insert("", "end", values=(
                c["name"], str(c["documents"]), _qty(c["units"]),
                _money(c["value"]), f"{c['share']:.1f} %",
            ), tags=("evenrow" if i % 2 == 0 else "oddrow",))
        self._toggle_note(self._tables["customer"], not data["by_customer"])

        # by product
        tree = self._tables["product"]["tree"]
        tree.delete(*tree.get_children())
        for i, p in enumerate(data["by_product"]):
            tags = ["best"] if i == 0 else [
                "evenrow" if i % 2 == 0 else "oddrow"]
            tree.insert("", "end", values=(
                p["name"], _qty(p["units"]), str(p["documents"]),
                _money(p["value"]), f"{p['share']:.1f} %",
            ), tags=tags)
        self._toggle_note(self._tables["product"], not data["by_product"])

    # --------------------------------------------------------
    # EXPORT
    # --------------------------------------------------------

    def _filters(self):
        return {
            "from_date": self._parse_optional(self.from_var.get()),
            "to_date": self._parse_optional(self.to_var.get()),
            "doc_type": self.type_var.get(),
            "search": self.search_var.get(),
        }

    def _default_name(self, ext):
        return f"SalesRegister_{date.today().strftime('%Y-%m-%d')}.{ext}"

    def _export_csv(self):
        if export_csv is None:
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="Export Sales Register as CSV",
            defaultextension=".csv",
            initialfile=self._default_name("csv"),
            filetypes=[("CSV file", "*.csv")],
        )
        if not path:
            return
        try:
            export_csv(path, **self._filters())
        except Exception as e:
            messagebox.showerror(
                "Export CSV", f"Could not export:\n{e}", parent=self)
            return
        messagebox.showinfo("Export CSV", f"Saved to:\n{path}", parent=self)

    def _export_pdf(self):
        if export_pdf is None:
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="Export Sales Register as PDF",
            defaultextension=".pdf",
            initialfile=self._default_name("pdf"),
            filetypes=[("PDF file", "*.pdf")],
        )
        if not path:
            return
        try:
            export_pdf(path, **self._filters())
        except Exception as e:
            messagebox.showerror(
                "Export PDF", f"Could not export:\n{e}", parent=self)
            return
        messagebox.showinfo("Export PDF", f"Saved to:\n{path}", parent=self)
