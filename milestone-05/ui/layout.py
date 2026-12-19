"""Tata letak halaman: sidebar riwayat, area chat, dan panel transparansi."""
from __future__ import annotations

from pathlib import Path

import gradio as gr

from config import APP_SUBTITLE, APP_TITLE, EXAMPLES, MAX_INPUT_CHARS
from ui.components import render_lamps, render_sources, render_trace

CSS_PATH = Path(__file__).with_name("styles.css")
THEME = gr.themes.Default(
    primary_hue="slate", neutral_hue="slate", radius_size="md", spacing_size="md",
    font=[gr.themes.GoogleFont("Inter"), "Segoe UI", "system-ui", "sans-serif"],
    font_mono=["ui-monospace", "Consolas", "monospace"],
)


def build_demo(h) -> gr.Blocks:
    """Susun komponen dan sambungkan ke handler `h` (lihat app.py)."""
    with gr.Blocks(title=f"{APP_TITLE} - Asisten Perpustakaan") as demo:
        session = gr.State(h.create_session_state)
        store = gr.State(h.new_store)

        with gr.Sidebar(open=True, width=290):
            gr.Markdown("### Riwayat percakapan")
            new_btn = gr.Button("Percakapan baru", variant="primary")
            history_list = gr.Radio(choices=[], value=None, show_label=False,
                                    elem_id="mn-history", interactive=True)
            gr.Markdown("Tiap percakapan punya konteksnya sendiri. Pilih salah satu untuk melanjutkannya.")

        gr.HTML(f'<div id="mn-title"><h1>{APP_TITLE}</h1><p>{APP_SUBTITLE}</p></div>')

        with gr.Row(equal_height=False):
            with gr.Column(scale=6, min_width=340):
                chatbot = gr.Chatbot(
                    height="58vh", show_label=False, autoscroll=True, buttons=["copy"],
                    placeholder="Tanyakan buku atau prosedur layanan perpustakaan. "
                                "Jawaban selalu disertai sumbernya.",
                )
                with gr.Row():
                    msg = gr.Textbox(
                        placeholder="Tulis pertanyaan, lalu tekan Enter", show_label=False,
                        lines=1, max_lines=5, max_length=MAX_INPUT_CHARS, autofocus=True, scale=8, min_width=200,
                    )
                    send_btn = gr.Button("Kirim", variant="primary", scale=1, min_width=90)
                    stop_btn = gr.Button("Hentikan", scale=1, min_width=90)
                gr.Examples(examples=[[e] for e in EXAMPLES], inputs=msg, label="Contoh pertanyaan")
                reset_btn = gr.Button("Reset percakapan ini", size="sm")
            with gr.Column(scale=4, min_width=320):
                meta = gr.Markdown("Menyiapkan model pencarian…", elem_id="mn-meta")
                with gr.Tabs():
                    with gr.Tab("Sumber"):
                        sources = gr.HTML(render_sources(None))
                    with gr.Tab("Jejak agen"):
                        trace = gr.HTML(render_trace(None))
                    with gr.Tab("Status alat"):
                        lamps = gr.HTML(render_lamps(None))
                        sysmd = gr.Markdown("")

        outs = [chatbot, msg, session, store, history_list, sources, trace, lamps, sysmd, meta]
        e1 = msg.submit(h.respond, [msg, chatbot, session, store], outs)
        e2 = send_btn.click(h.respond, [msg, chatbot, session, store], outs)
        stop_btn.click(None, None, None, cancels=[e1, e2])
        new_btn.click(h.new_chat, [chatbot, session, store], outs, cancels=[e1, e2])
        reset_btn.click(h.reset_chat, [session, store], outs, cancels=[e1, e2])
        history_list.input(h.switch_chat, [history_list, chatbot, session, store], outs, cancels=[e1, e2])
        demo.load(h.warm, None, [meta])
    return demo
