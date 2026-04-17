import os
import sys
import subprocess
import threading
import datetime
import customtkinter as ctk
from tkinter import filedialog, messagebox, BooleanVar

# ─── D&D サポート ────────────────────────────────────────────
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

APP_NAME    = "ビルドしまし～ん"
APP_VERSION = "1.0.0"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ─── extras.txt パーサー ─────────────────────────────────────
def parse_extras_txt(txt_path):
    """
    extras.txt を解析して hidden-import / add-data リストを返す。
    書き方:
      hidden-import: モジュール名   → --hidden-import に変換
      add-data: 元パス;先パス       → --add-data に変換
      モジュール名のみ              → hidden-import 扱い
      # から始まる行               → コメント（無視）
    """
    hidden_imports = []
    add_data       = []
    with open(txt_path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            low = line.lower()
            if low.startswith("hidden-import:"):
                mod = line[len("hidden-import:"):].strip()
                if mod:
                    hidden_imports.append(mod)
            elif low.startswith("add-data:"):
                data = line[len("add-data:"):].strip()
                if data:
                    add_data.append(data)
            else:
                # プレーンなモジュール名として扱う
                hidden_imports.append(line)
    return hidden_imports, add_data


EXTRAS_TEMPLATE = """\
# ====================================================
# ビルドしまし～ん 追加設定ファイル
# ====================================================
#
# 行頭が # の行はコメントです（無視されます）
#
# ■ 追加インポート（PyInstaller が自動検出できないライブラリ）
#   hidden-import: ライブラリ名
#   または、ライブラリ名だけでも OK
#
#   例:
#   hidden-import: customtkinter
#   hidden-import: PIL
#   hidden-import: cv2
#   tkinterdnd2
#
# ■ 同梱するデータファイル
#   add-data: 元パス;パッケージ内の格納先パス
#   （セパレータは Windows でも ; を使用）
#
#   例:
#   add-data: assets/;assets/
#   add-data: config.json;.
#
# ====================================================

# ここから設定を記述してください
# hidden-import:

"""

# ─── ビルド処理（別スレッド） ────────────────────────────────
def build_exe(py_path, ico_path, txt_paths, output_dir,
              onefile, windowed, log_func, on_done):
    try:
        cmd = [sys.executable, "-m", "PyInstaller"]

        if onefile:
            cmd.append("--onefile")
        else:
            cmd.append("--onedir")

        if windowed:
            cmd.append("--windowed")

        if ico_path and os.path.isfile(ico_path):
            cmd.extend(["--icon", ico_path])

        if output_dir:
            cmd.extend(["--distpath", output_dir])

        # 作業ディレクトリをスクリプトのフォルダに（.spec / build が散らからないよう）
        work_dir = os.path.dirname(os.path.abspath(py_path))
        cmd.extend(["--workpath", os.path.join(work_dir, "build")])
        cmd.extend(["--specpath", work_dir])

        # extras.txt の解析
        for txt_path in txt_paths:
            if not os.path.isfile(txt_path):
                continue
            hidden_imports, add_data_list = parse_extras_txt(txt_path)
            for hi in hidden_imports:
                cmd.extend(["--hidden-import", hi])
            for ad in add_data_list:
                cmd.extend(["--add-data", ad])

        cmd.append(py_path)

        log_func(f"▶ 実行コマンド:\n  {' '.join(cmd)}\n")

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=work_dir,
        )

        for line in proc.stdout:
            log_func(line.rstrip())

        proc.wait()

        if proc.returncode == 0:
            dist_path = output_dir or os.path.join(work_dir, "dist")
            log_func(f"\n✅ ビルド成功！  出力先: {dist_path}")
        else:
            log_func(f"\n❌ ビルド失敗（終了コード: {proc.returncode}）")

    except FileNotFoundError:
        log_func("❌ PyInstaller が見つかりません。\n   pip install pyinstaller  を実行してください。")
    except Exception as e:
        log_func(f"❌ 予期しないエラー: {e}")
    finally:
        on_done()


# ─── ベースクラス（D&D 対応 / 非対応 で切り替え） ─────────────
if HAS_DND:
    class _AppBase(ctk.CTk):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            TkinterDnD._require(self)
else:
    _AppBase = ctk.CTk


# ─── メイン GUI ─────────────────────────────────────────────
class BuildMashinApp(_AppBase):

    BADGE_COLORS = {
        "py":  ("#1e4f8a", "#7ec8e3"),
        "ico": ("#1e5c1e", "#7ee37e"),
        "txt": ("#5c4a1e", "#e3c87e"),
    }

    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME}  v{APP_VERSION}")
        self.geometry("720x860")
        self.minsize(640, 700)
        self.configure(fg_color="#0f0f13")

        self._py_path   = None   # .py  (1つ)
        self._ico_path  = None   # .ico (1つ)
        self._txt_paths = []     # .txt (複数可)
        self._building  = False

        self._build_ui()

    # ══════════════════════════════════════════════════════
    #  UI 構築
    # ══════════════════════════════════════════════════════
    def _build_ui(self):
        # ── ヘッダー ──
        header = ctk.CTkFrame(self, fg_color="#16161e", corner_radius=0, height=64)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        ctk.CTkLabel(
            header,
            text=f"✦  {APP_NAME}",
            font=ctk.CTkFont("Courier New", 18, "bold"),
            text_color="#7ec8e3",
        ).pack(side="left", padx=24, pady=16)
        ctk.CTkLabel(
            header,
            text=f"v{APP_VERSION}",
            font=ctk.CTkFont("Courier New", 10),
            text_color="#444",
        ).pack(side="left")
        if not HAS_DND:
            ctk.CTkLabel(
                header,
                text="⚠ D&D無効 (pip install tkinterdnd2)",
                font=ctk.CTkFont("Courier New", 10),
                text_color="#e3a07e",
            ).pack(side="right", padx=16)

        # ── スクロール可能なメインエリア ──
        scroll = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color="#2a2a3a",
            scrollbar_button_hover_color="#3a3a5a",
        )
        scroll.pack(fill="both", expand=True)
        main = scroll

        # ─── ファイル追加セクション ───────────────────────
        self._section(main, "📥  ファイルを追加  (.py / .ico / .txt)")

        # D&D ゾーン
        self.drop_zone = ctk.CTkFrame(
            main, fg_color="#16161e", corner_radius=8,
            border_width=2, border_color="#2a2a4a",
        )
        self.drop_zone.pack(fill="x", pady=(4, 6))

        if HAS_DND:
            self.drop_zone.drop_target_register(DND_FILES)
            self.drop_zone.dnd_bind("<<Drop>>", self._on_drop)

        # ファイルリスト / ヒント（drop_zone 内に表示）
        self._file_list_inner = ctk.CTkFrame(self.drop_zone, fg_color="transparent")
        self._file_list_inner.pack(fill="x", padx=8, pady=8)
        self._refresh_file_list()

        # ボタン行
        btn_row = ctk.CTkFrame(main, fg_color="transparent")
        btn_row.pack(fill="x", pady=(0, 6))
        ctk.CTkButton(
            btn_row, text="ファイルを追加", width=140, height=32,
            font=ctk.CTkFont("Courier New", 11),
            fg_color="#1a3a5c", hover_color="#1e6fa3",
            command=self._pick_files,
        ).pack(side="left")
        ctk.CTkButton(
            btn_row, text="全てクリア", width=110, height=32,
            font=ctk.CTkFont("Courier New", 11),
            fg_color="#3a1a1a", hover_color="#8b2020",
            command=self._clear_all_files,
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(
            btn_row, text="extras.txt テンプレ生成", width=190, height=32,
            font=ctk.CTkFont("Courier New", 11),
            fg_color="#2a2a1a", hover_color="#5a5a1a",
            command=self._generate_template,
        ).pack(side="right")

        ctk.CTkFrame(main, fg_color="#2a2a3a", height=1).pack(fill="x", pady=8)

        # ─── ビルドオプション ─────────────────────────────
        self._section(main, "⚙️  ビルドオプション")
        opts = ctk.CTkFrame(main, fg_color="#16161e", corner_radius=8)
        opts.pack(fill="x", pady=(4, 8))

        self._onefile_var  = BooleanVar(value=True)
        self._windowed_var = BooleanVar(value=True)

        row1 = ctk.CTkFrame(opts, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkCheckBox(
            row1, text="ワンファイル出力 (--onefile)",
            variable=self._onefile_var,
            font=ctk.CTkFont("Courier New", 12), text_color="#ccc",
            fg_color="#1e6fa3", hover_color="#2a92d4", checkmark_color="white",
        ).pack(side="left")

        row2 = ctk.CTkFrame(opts, fg_color="transparent")
        row2.pack(fill="x", padx=12, pady=(0, 4))
        ctk.CTkCheckBox(
            row2, text="コンソール非表示 (--windowed)",
            variable=self._windowed_var,
            font=ctk.CTkFont("Courier New", 12), text_color="#ccc",
            fg_color="#1e6fa3", hover_color="#2a92d4", checkmark_color="white",
        ).pack(side="left")

        out_row = ctk.CTkFrame(opts, fg_color="transparent")
        out_row.pack(fill="x", padx=12, pady=(6, 12))
        ctk.CTkLabel(
            out_row, text="出力先:", width=72,
            font=ctk.CTkFont("Courier New", 12), text_color="#aaa",
        ).pack(side="left")
        self.output_entry = ctk.CTkEntry(
            out_row, width=360,
            font=ctk.CTkFont("Courier New", 11),
            placeholder_text="空欄 = .py と同じフォルダの dist/",
            fg_color="#1a1a24", border_color="#333",
        )
        self.output_entry.pack(side="left", padx=6)
        ctk.CTkButton(
            out_row, text="参照", width=60, height=28,
            font=ctk.CTkFont("Courier New", 11),
            fg_color="#222233", hover_color="#2a2a4a",
            command=self._pick_output,
        ).pack(side="left")

        ctk.CTkFrame(main, fg_color="#2a2a3a", height=1).pack(fill="x", pady=4)

        # ─── ビルド実行ボタン ─────────────────────────────
        self.btn_build = ctk.CTkButton(
            main, text="🔨  ビルド実行", height=54,
            font=ctk.CTkFont("Courier New", 15, "bold"),
            fg_color="#1e6fa3", hover_color="#2a92d4", corner_radius=8,
            command=self._run_build,
        )
        self.btn_build.pack(fill="x", pady=(8, 12))

        ctk.CTkFrame(main, fg_color="#2a2a3a", height=1).pack(fill="x", pady=2)

        # ─── ログ ─────────────────────────────────────────
        self._section(main, "📋  ログ")
        self.log_box = ctk.CTkTextbox(
            main, height=260,
            font=ctk.CTkFont("Courier New", 11),
            fg_color="#0d0d16", text_color="#c8e6f0",
            border_color="#222", border_width=1, corner_radius=6,
        )
        self.log_box.pack(fill="x")
        self.log_box.configure(state="disabled")

        ctk.CTkButton(
            main, text="ログをクリア", height=28, width=120,
            font=ctk.CTkFont("Courier New", 11),
            fg_color="#1a1a24", hover_color="#2a2a3a",
            command=self._clear_log,
        ).pack(anchor="e", pady=(4, 16))

    # ══════════════════════════════════════════════════════
    #  ファイル管理
    # ══════════════════════════════════════════════════════
    def _on_drop(self, event):
        raw_paths = self.tk.splitlist(event.data)
        for p in raw_paths:
            self._add_file(p.strip("{}"))

    def _pick_files(self):
        paths = filedialog.askopenfilenames(
            title="ファイルを選択",
            filetypes=[
                ("対応ファイル", "*.py *.ico *.txt"),
                ("Python スクリプト", "*.py"),
                ("アイコン", "*.ico"),
                ("テキスト設定", "*.txt"),
                ("すべて", "*.*"),
            ],
        )
        for p in paths:
            self._add_file(p)

    def _add_file(self, path):
        if not os.path.isfile(path):
            return
        ext  = os.path.splitext(path)[1].lower()
        name = os.path.basename(path)

        if ext == ".py":
            if self._py_path and self._py_path != path:
                self.log(f"⚠️  .py は1つのみ有効: {name} で置き換えました")
            self._py_path = path
            # 出力先デフォルトを自動セット
            if not self.output_entry.get().strip():
                self.output_entry.insert(0, os.path.join(os.path.dirname(path), "dist"))

        elif ext == ".ico":
            if self._ico_path and self._ico_path != path:
                self.log(f"⚠️  .ico は1つのみ有効: {name} で置き換えました")
            self._ico_path = path

        elif ext == ".txt":
            if path not in self._txt_paths:
                self._txt_paths.append(path)
            else:
                self.log(f"ℹ️  既に追加済み: {name}")
                return
        else:
            self.log(f"⚠️  非対応の拡張子: {name}  (.py / .ico / .txt のみ)")
            return

        self._refresh_file_list()
        self.log(f"📎 追加: {name}")

    def _remove_file(self, kind, path):
        if kind == "py":
            self._py_path = None
        elif kind == "ico":
            self._ico_path = None
        elif kind == "txt" and path in self._txt_paths:
            self._txt_paths.remove(path)
        self._refresh_file_list()
        self.log(f"🗑 削除: {os.path.basename(path)}")

    def _clear_all_files(self):
        self._py_path   = None
        self._ico_path  = None
        self._txt_paths = []
        self._refresh_file_list()
        self.log("🗑 全ファイルをクリアしました")

    def _refresh_file_list(self):
        for w in self._file_list_inner.winfo_children():
            w.destroy()

        entries = []
        if self._py_path:
            entries.append(("py",  self._py_path))
        if self._ico_path:
            entries.append(("ico", self._ico_path))
        for p in self._txt_paths:
            entries.append(("txt", p))

        if not entries:
            hint = "ここにファイルをドラッグ＆ドロップ" if HAS_DND else "「ファイルを追加」ボタンでファイルを選択"
            ctk.CTkLabel(
                self._file_list_inner,
                text=hint,
                font=ctk.CTkFont("Courier New", 12),
                text_color="#444",
            ).pack(pady=16)
            return

        for kind, path in entries:
            bg, fg = self.BADGE_COLORS[kind]
            ext    = f".{kind}"
            name   = os.path.basename(path)
            folder = os.path.dirname(path)

            row = ctk.CTkFrame(self._file_list_inner, fg_color="#0f0f18", corner_radius=6)
            row.pack(fill="x", pady=2)

            # タイプバッジ
            ctk.CTkLabel(
                row, text=ext, width=36, height=22,
                font=ctk.CTkFont("Courier New", 10, "bold"),
                fg_color=bg, text_color=fg, corner_radius=4,
            ).pack(side="left", padx=(8, 6), pady=6)

            # ファイル名
            ctk.CTkLabel(
                row, text=name,
                font=ctk.CTkFont("Courier New", 11),
                text_color="#ddd", anchor="w",
            ).pack(side="left", fill="x", expand=True)

            # フォルダパス（薄く）
            ctk.CTkLabel(
                row, text=folder,
                font=ctk.CTkFont("Courier New", 9),
                text_color="#444", anchor="e",
            ).pack(side="left", padx=(0, 6))

            # 削除ボタン
            ctk.CTkButton(
                row, text="✕", width=28, height=22,
                font=ctk.CTkFont("Courier New", 10),
                fg_color="#2a1a1a", hover_color="#8b2020",
                text_color="#e87e7e",
                command=lambda k=kind, p=path: self._remove_file(k, p),
            ).pack(side="right", padx=8, pady=6)

    # ══════════════════════════════════════════════════════
    #  テンプレート生成
    # ══════════════════════════════════════════════════════
    def _generate_template(self):
        default_dir = os.path.dirname(self._py_path) if self._py_path else os.path.expanduser("~")
        path = filedialog.asksaveasfilename(
            title="テンプレートを保存",
            initialdir=default_dir,
            initialfile="extras.txt",
            defaultextension=".txt",
            filetypes=[("テキストファイル", "*.txt")],
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(EXTRAS_TEMPLATE)
        self._add_file(path)
        self.log(f"📄 テンプレートを生成して追加しました: {os.path.basename(path)}")

    # ══════════════════════════════════════════════════════
    #  出力先
    # ══════════════════════════════════════════════════════
    def _pick_output(self):
        d = filedialog.askdirectory(title="出力先フォルダを選択")
        if d:
            self.output_entry.delete(0, "end")
            self.output_entry.insert(0, d)

    # ══════════════════════════════════════════════════════
    #  ビルド実行
    # ══════════════════════════════════════════════════════
    def _run_build(self):
        if self._building:
            return
        if not self._py_path:
            messagebox.showerror("エラー", ".py ファイルを追加してください")
            return

        self._building = True
        self.btn_build.configure(state="disabled", text="ビルド中…  しばらくお待ちください")

        output_dir = self.output_entry.get().strip() or None

        self.log(f"\n{'═' * 52}")
        self.log(f"🔨 ビルド開始: {os.path.basename(self._py_path)}")
        self.log(f"{'═' * 52}")

        threading.Thread(
            target=build_exe,
            args=(
                self._py_path,
                self._ico_path,
                self._txt_paths,
                output_dir,
                self._onefile_var.get(),
                self._windowed_var.get(),
                self.log,
                self._build_done,
            ),
            daemon=True,
        ).start()

    def _build_done(self):
        self._building = False
        self.after(0, lambda: self.btn_build.configure(state="normal", text="🔨  ビルド実行"))

    # ══════════════════════════════════════════════════════
    #  ログ
    # ══════════════════════════════════════════════════════
    def log(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        def _do():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"[{ts}] {msg}\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.after(0, _do)

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    # ══════════════════════════════════════════════════════
    #  ヘルパー
    # ══════════════════════════════════════════════════════
    def _section(self, parent, title):
        ctk.CTkLabel(
            parent, text=title,
            font=ctk.CTkFont("Courier New", 13, "bold"),
            text_color="#7ec8e3",
        ).pack(anchor="w", pady=(10, 2))


if __name__ == "__main__":
    app = BuildMashinApp()
    app.mainloop()
