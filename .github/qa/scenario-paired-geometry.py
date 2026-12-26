"""Paired, source-locked Qt geometry diagnostic. No provider/network invocation."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

REFS = {
    "base": "3efe1be4987dab634ef592ba86f096b3bbaa4f43",
    "responsive": "80b4653c4fd2cd75ea018064f75f2cba9aa83f7a",
    "skip": "a19996432a3ae3fa30021fc77f61d63c4f93db98",
}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("role", choices=REFS)
    parser.add_argument("checkout")
    parser.add_argument("baseline_widths", nargs="?")
    args=parser.parse_args()
    root=Path(args.checkout).resolve(strict=True)
    check=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    if check!=REFS[args.role]:
        raise SystemExit(2)
    sys.path.insert(0,str(root))
    import pytest  # Preload the existing test dependency before subprocess guards.
    from PySide6 import __version__ as qt_version
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from app import i18n_en,i18n_zh
    from app.ui.pages.scenario import ScenarioPage
    from app.ui.theme import QSS
    from core import i18n,platform_win as pw,resume_comparison as rc
    if qt_version!="6.12.1":
        raise SystemExit(2)
    app=QApplication(["paired-geometry","-platform","offscreen"])
    assert app.platformName()=="offscreen"
    i18n.register_all({"en":i18n_en.CATALOG,"zh":i18n_zh.CATALOG})
    old=i18n.get_language()
    forbidden=Mock(side_effect=AssertionError("unexpected provider/network operation"))
    refs={}
    if args.baseline_widths:
        refs=json.loads(Path(args.baseline_widths).read_text(encoding="utf-8"))
        assert set(refs)=={f"{lang}/{scale}" for lang in ("en","zh") for scale in (1.0,1.4,1.6)}
        assert all(type(w) is int and 813<=w<=4096 for w in refs.values())
    observed={}

    def settle():
        for _ in range(5):
            app.processEvents()
            QTest.qWait(15)

    def sz(value):
        return [value.width(),value.height()]

    def geometry(value):
        return [value.x(),value.y(),value.width(),value.height()]

    def widget_size(widget):
        return {"g":geometry(widget.geometry()),"min":sz(widget.minimumSize()),
                "hint":sz(widget.sizeHint()),"minhint":sz(widget.minimumSizeHint()),
                "max":sz(widget.maximumSize()),"visible":widget.isVisible()}

    def layout_items(layout,prefix="",depth=0):
        assert depth<=2 and layout.count()<=80
        rows=[]
        for i in range(layout.count()):
            item=layout.itemAt(i)
            if item is None:
                raise AssertionError("missing layout item")
            path=f"{prefix}/{i}"
            widget=item.widget()
            child=item.layout()
            kind=type(widget).__name__ if widget is not None else type(child).__name__ if child is not None else "spacer"
            if widget is not None:
                child=widget.layout()
            # Compact width-only diagnostic: item x/actual/min/hint,
            # widget actual/min/minhint/max, child layout min/hint.
            row=[path,kind,item.geometry().x(),item.geometry().width(),
                 item.minimumSize().width(),item.sizeHint().width(),
                 widget.width() if widget is not None else -1,
                 widget.minimumWidth() if widget is not None else -1,
                 widget.minimumSizeHint().width() if widget is not None else -1,
                 widget.maximumWidth() if widget is not None else -1,
                 child.minimumSize().width() if child is not None else -1,
                 child.sizeHint().width() if child is not None else -1,
                 int(item.isEmpty())]
            rows.append(row)
        # Retain every direct item; descend only into top binding minima
        # (ties included up to bounded 5) to localize a responsible row.
        if depth<2:
            ranked=sorted(range(len(rows)),key=lambda i:max(rows[i][4],rows[i][8],rows[i][10]),reverse=True)[:5]
            for i in ranked:
                item=layout.itemAt(i); widget=item.widget()
                child=widget.layout() if widget is not None else item.layout()
                if child is not None:
                    rows.extend(layout_items(child,f"{prefix}/{i}",depth+1))
        assert len(rows)<=1000
        return rows

    def measure(page, label, profile, requested):
        scroll=page._scenario_scroll
        inner=scroll.widget()
        # Read the immediate original gate and actual dimensions before any
        # sizeHint/minimumSizeHint/layout introspection can influence caches.
        raw={"hbar":scroll.horizontalScrollBar().maximum(),
             "page":[page.width(),page.height()],
             "viewport":[scroll.viewport().width(),scroll.viewport().height()],
             "inner":[inner.width(),inner.height()]}
        layout=inner.layout()
        nav=page.layout().itemAt(0).widget()
        assert nav is not None and layout is not None
        rows=layout_items(layout,"inner")
        nav_rows=layout_items(nav.layout(),"nav")
        packet={"role":args.role,"profile":profile,"stage":label,"request":requested,
            "raw_first":raw,
            "page":widget_size(page),"root_min":sz(page.layout().minimumSize()),
            "nav":widget_size(nav),"scroll":widget_size(scroll),
            "viewport":sz(scroll.viewport().size()),"inner":widget_size(inner),
            "inner_layout_min":sz(layout.minimumSize()),"inner_layout_hint":sz(layout.sizeHint()),
            "hbar_after_introspection":scroll.horizontalScrollBar().maximum(),
            "page_after_introspection":[page.width(),page.height()],
            "viewport_after_introspection":[scroll.viewport().width(),scroll.viewport().height()],
            "inner_after_introspection":[inner.width(),inner.height()],
            "vbar":scroll.verticalScrollBar().maximum(),"rows":rows,"nav_rows":nav_rows}
        # Geometry evidence only: no label text, report data, IP, state or logs.
        print("QA_LAN_GEOM="+json.dumps(packet,sort_keys=True,separators=(",",":")),flush=True)
        return raw["page"][0]

    def resume(page):
        first=object()
        assert page.begin_resume("baseline",first)
        page.finish_resume(first,rc.ResumeSnapshot(((64,0,0),)*4,"internet",(256,250,1,1,1,1,1,1)))
        second=object()
        assert page.begin_resume("after",second)
        page.finish_resume(second,rc.ResumeSnapshot(((0,0,64),)*4,"not_reported",(256,1,250,1,1,1,1,1)))
        assert page._resume_before is not None and page._resume_after is not None

    def one_resume(lang,scale,w,tag):
        i18n.set_language(lang)
        page=ScenarioPage(SimpleNamespace(report=None))
        profile=f"resume/{lang}/{scale}/{tag}"
        try:
            page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
            page.resize(w,700);page.show()
            # Reproduce existing test ordering exactly: do not measure or
            # process events before the two synthetic resume completions.
            resume(page)
            app.processEvents()
            requested_actual=measure(page,"first_event_after_resume",profile,[w,700])
            settle()
            measure(page,"settled_after_resume",profile,[w,700])
            return requested_actual
        finally:
            page.close();page.deleteLater();settle()

    def pre_resume(lang,scale,w,tag):
        # Separate fresh page to avoid perturbing the original test-order
        # sample through layout minimum/sizeHint inspection before resume.
        i18n.set_language(lang)
        page=ScenarioPage(SimpleNamespace(report=None))
        try:
            page.setStyleSheet(re.sub(r"font-size: ([0-9.]+)pt",lambda m:f"font-size: {float(m[1])*scale}pt",QSS))
            page.resize(w,700);page.show();app.processEvents()
            measure(page,"first_event_before_resume",f"resume/{lang}/{scale}/{tag}",[w,700])
            settle()
            measure(page,"settled_before_resume",f"resume/{lang}/{scale}/{tag}",[w,700])
        finally:
            page.close();page.deleteLater();settle()

    def ip_case():
        # Exact synthetic model from each checkout, not a cross-version guess.
        # The later font/measurement/settle sequence is diagnostic only,
        # not an exact reproduction of the full fit_and_scroll fixture.
        ns=runpy.run_path(str(root/"tests/test_ip_address_states.py"))
        value=ns["_mixed"]()
        i18n.set_language("en")
        page=ScenarioPage(SimpleNamespace(report=None))
        try:
            page.setStyleSheet(QSS);page.resize(810,640);page.show();app.processEvents()
            label=page.ip_states_result
            page.finish_ip_states(value);app.processEvents()
            style=label.styleSheet()
            for lang in ("en","zh"):
                i18n.set_language(lang);page.retranslate();app.processEvents()
                for w,h in ((810,640),(570,460)):
                    page.resize(w,h);app.processEvents()
                    prof=f"ip/{lang}/{w}x{h}"
                    measure(page,"request_before_font",prof,[w,h])
                    for large,stage in ((False,"normal"),(True,"large"),(False,"normal_restored")):
                        label.setStyleSheet(style+(";font-size:24pt;" if large else ""));app.processEvents()
                        measure(page,stage,prof,[w,h])
                        settle()
                        measure(page,stage+"_settled",prof,[w,h])
        finally:
            page.close();page.deleteLater();settle()

    try:
        with patch.multiple(pw,run_ps=forbidden,run_ps_json=forbidden,run_cmd=forbidden,collect_adapters=forbidden), \
             patch.multiple(socket,socket=forbidden,getaddrinfo=forbidden), \
             patch.multiple(subprocess,run=forbidden,Popen=forbidden):
            if args.role in ("base","responsive"):
                for lang in ("en","zh"):
                    for scale in (1.0,1.4,1.6):
                        key=f"{lang}/{scale}"
                        observed[key]=one_resume(lang,scale,813,"requested")
                        pre_resume(lang,scale,813,"requested")
                        if refs:
                            one_resume(lang,scale,refs[key],"baseline_actual")
                            pre_resume(lang,scale,refs[key],"baseline_actual")
            if args.role in ("base","skip"):
                ip_case()
        assert forbidden.call_count==0
        print("QA_LAN_GEOM_ROLE="+args.role+";NO_PROVIDER=PASS",flush=True)
        if args.role=="base":
            # Caller redirects this fixed numeric map into its owned temp.
            print("QA_LAN_BASE_WIDTHS="+json.dumps(observed,sort_keys=True,separators=(",",":")),flush=True)
    finally:
        i18n.set_language(old);settle()


if __name__=="__main__":
    main()
