"""Explicit bounded decision-action-observation loop and evidence IDs."""
import asyncio
import json
import time
from api_usage import LocalRateLimit
from api_reliability import ProviderRateLimit, RequestQueueBusy, error_code
from schemas import Decision, RagArgs, SearchArgs, AvailabilityArgs, PlanArgs

ARGUMENTS = {"rag_search":RagArgs,"search_books":SearchArgs,
             "check_availability":AvailabilityArgs,"plan_search":PlanArgs}
MAX_STEPS = 6

class Agent:
    def __init__(self, llm, tools, max_steps=MAX_STEPS):
        self.llm, self.tools, self.max_steps = llm, tools, max_steps

    async def run(self, query):
        start = time.perf_counter()
        trace, observations, evidence, seen = [], [], {}, set()
        empty_queries = set()
        search_queries = set()
        recovery_notice_sent = False
        fragment_context = False
        def done(answer, status):
            return {"answer":answer,"status":status,"trace":trace,
                    "latency_ms":round((time.perf_counter()-start)*1000,2)}
        if not isinstance(query,str) or not query.strip() or len(query)>2000:
            return done("Masukkan pertanyaan perpustakaan yang valid (maksimal 2000 karakter).","REFUSED")
        for step in range(1,self.max_steps+1):
            t = time.perf_counter()
            try:
                raw = await asyncio.wait_for(self.llm.decide(query,observations,evidence),timeout=45)
            except LocalRateLimit as exc:
                trace.append({"step":step,"action":"model","status":"RATE_LIMITED",
                              "window":exc.window,"retry_after_seconds":exc.retry_after})
                return done("Batas penggunaan Gemini lokal tercapai. Coba kembali setelah "
                            f"sekitar {exc.retry_after} detik.","RATE_LIMITED")
            except ProviderRateLimit as exc:
                trace.append({"step":step,"action":"model","status":"RATE_LIMITED",
                              "http_code":429,"retry_after_seconds":exc.retry_after})
                hint = (f" Coba kembali setelah setidaknya {exc.retry_after} detik."
                        if exc.retry_after is not None else " Periksa kuota Google AI Studio dan coba kembali nanti.")
                return done("Gemini membatasi permintaan (HTTP 429)." + hint,"RATE_LIMITED")
            except RequestQueueBusy:
                trace.append({"step":step,"action":"model","status":"BUSY"})
                return done("Antrean request Gemini sedang sibuk. Coba kembali nanti.","BUSY")
            except Exception as exc:
                diagnostic = {"error_type":type(exc).__name__}
                code = error_code(exc)
                if code is not None:
                    diagnostic["http_code"] = code
                trace.append({"step":step,"action":"model","status":"ERROR",**diagnostic})
                return done("Model tidak dapat diakses. Periksa konfigurasi model/API dan koneksi.","ERROR")
            try:
                d = Decision.model_validate_json(raw)
                if d.action == "refuse":
                    # A successful transport with zero hits is not an out-of-domain request.
                    needs_retry = (len(search_queries) == 1 or
                                   (fragment_context and len(empty_queries) == 2 and
                                    len(search_queries) == 2 and step + 2 <= self.max_steps))
                    if empty_queries and not evidence and needs_retry:
                        if not recovery_notice_sent and step < self.max_steps:
                            recovery_notice_sent = True
                            msg = ("Pencarian katalog pertama tidak menemukan hasil. "
                                   "Coba search_books dengan kata kunci berbeda dan lebih sederhana, "
                                   "misalnya judul tanpa nama penulis. Jangan ulangi query yang sama.")
                            if fragment_context:
                                msg = ("Katalog mencari metadata, bukan isi buku. Coba kata kunci berbeda "
                                       "berisi topik inti dan teknologi utama saja; hilangkan rincian dataset "
                                       "atau contoh kasus. Jangan mengulang query. Sebut hasil sebagai kandidat.")
                            observations.append({"status":"ERROR","message":msg})
                            trace.append({"step":step,"action":"validate","status":"ERROR",
                                          "message":msg})
                            continue
                    trace.append({"step":step,"action":"refuse","status":"OK"})
                    if empty_queries and not evidence:
                        return done("Pencarian katalog belum menemukan buku yang cocok. "
                                    "Coba petunjuk topik yang lebih umum atau judul/nama penulis jika diingat.","REFUSED")
                    # Do not emit ungrounded model assertions as a refusal.
                    return done("Maaf, informasi yang diperlukan belum ditemukan atau pertanyaan di luar cakupan perpustakaan.","REFUSED")
                if d.action == "final":
                    if not d.claims or any(i not in evidence for c in d.claims for i in c.evidence):
                        raise ValueError("Final membutuhkan ID bukti yang valid.")
                    lines = [c.text + " " + " ".join(f"[{i}]" for i in c.evidence) for c in d.claims]
                    used = dict.fromkeys(i for c in d.claims for i in c.evidence)
                    lines += ["", "Sumber:"] + [f"[{i}] {evidence[i]['label']}" for i in used]
                    trace.append({"step":step,"action":"final","status":"OK","evidence":list(used)})
                    return done("\n".join(lines),"OK")
                args = ARGUMENTS[d.action].model_validate(d.arguments).model_dump()
                fingerprint = (d.action,json.dumps(args,sort_keys=True))
                if fingerprint in seen:
                    raise ValueError("Panggilan identik sudah dilakukan. Gunakan hasil sebelumnya atau akhiri.")
                if d.action == "search_books":
                    normalized = " ".join(args["query"].casefold().split())
                    if normalized in empty_queries:
                        raise ValueError("Query ini sudah menghasilkan nol buku. Ubah kata kunci, bukan hanya limit.")
                    search_queries.add(normalized)
                seen.add(fingerprint)
            except Exception as exc:
                msg = str(exc)[:500]
                observations.append({"status":"ERROR","message":msg})
                trace.append({"step":step,"action":"validate","status":"ERROR","message":msg})
                continue
            try:
                result = await asyncio.wait_for(self.tools(d.action,args),timeout=30)
                if not isinstance(result,dict):
                    raise ValueError("Hasil tool tidak valid.")
            except Exception as exc:
                result = {"status":"ERROR","message":"Tool gagal atau timeout. Pilih tindakan lain atau akhiri.",
                          "error_type":type(exc).__name__}
                code = error_code(exc)
                if code is not None:
                    result["http_code"] = code
            ids = []
            def add(label, data):
                i = f"E{len(evidence)+1}"
                evidence[i] = {"label":label,"data":data}
                ids.append(i)
            status = result.get("status","OK")
            if d.action == "plan_search" and status == "OK":
                fragment_context = args["context"] and not args["title_author"]
            if d.action == "search_books" and status == "OK" and result.get("books") == []:
                empty_queries.add(" ".join(args["query"].casefold().split()))
                status = "NO_RESULTS"
                result = {**result, "status":status,
                          "message":"Katalog merespons tetapi tidak menemukan buku untuk query ini."}
            if d.action == "rag_search" and status == "OK":
                for hit in result.get("sources",[]):
                    add(f"{hit.get('organization', 'Korpus SOP')} | {hit['source']} | chunk {hit['chunk_index']}",hit)
            elif d.action == "search_books" and status == "OK":
                for book in result.get("books",[]):
                    add(result["source"] + " | " + str(book.get("url") or book.get("book_id")),book)
            elif d.action == "check_availability" and status in {"OK","UNAVAILABLE","NOT_FOUND"}:
                add(result.get("source","MCP check_availability | status data"),result)
            observations.append({"action":d.action,"result":result,"evidence_ids":ids})
            trace.append({"step":step,"action":d.action,"arguments":args,"status":status,
                          "evidence_ids":ids,"observation":result,
                          "latency_ms":round((time.perf_counter()-t)*1000,2)})
        if empty_queries and not evidence:
            return done("Batas iterasi tercapai dan pencarian katalog belum menemukan buku yang cocok. "
                        "Coba petunjuk topik yang lebih umum.","CUTOFF")
        return done("Batas iterasi tercapai. Informasi belum cukup untuk menjawab secara aman.","CUTOFF")
