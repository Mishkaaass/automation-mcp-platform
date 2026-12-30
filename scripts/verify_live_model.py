"""Strict local inference evaluation and actual concurrent HTTP model exercise."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import statistics
import threading
import time
from urllib.request import build_opener, ProxyHandler

import uvicorn
from flowops.support import OllamaSelector, SupportService, factory, PORT
from scripts.support_eval import evaluate
from scripts.support_load import call


def identity(model, prefix):
    opener=build_opener(ProxyHandler({}))
    with opener.open("http://127.0.0.1:11434/api/version",timeout=5) as response:
        version=json.load(response)["version"]
    with opener.open("http://127.0.0.1:11434/api/tags",timeout=5) as response:
        models=json.load(response)["models"]
    selected=[item for item in models if item.get("name")==model or item.get("model")==model]
    if len(selected)!=1 or not selected[0]["digest"].startswith(prefix):
        raise RuntimeError("Local model digest differs from reviewed model tag")
    return {"runtime_version":version,"model":model,"digest":selected[0]["digest"]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",default="qwen2.5:1.5b")
    p.add_argument("--digest-prefix",default="65ec06548149")
    p.add_argument("--report",type=Path,required=True)
    a=p.parse_args()
    info=identity(a.model,a.digest_prefix)
    selector=OllamaSelector(a.model,timeout=45,require_inference=True)
    # Warm the actual model before measuring; no warm-up counted as a result.
    warm=SupportService(selector)
    reply=warm.ask(warm.new_session(),"warmup-model","shipping")
    if reply["mode"]!="ollama":
        raise RuntimeError("Warm-up did not perform real inference")
    quality=evaluate(selector)
    report={"identity":info,"quality":quality,"scope":"Actual CPU/GPU local Ollama; selected public evidence only, synthetic questions; no production SLA"}
    # Retain measured evidence even if the strict quality gate fails.
    def save():
        a.report.write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2),flush=True)
    save()
    service=SupportService(selector,model_slots=2)
    server=uvicorn.Server(uvicorn.Config(factory(service),host="127.0.0.1",port=PORT,
        limit_concurrency=128,timeout_keep_alive=5,access_log=False,proxy_headers=False))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    try:
        deadline=time.monotonic()+15
        while not server.started and thread.is_alive() and time.monotonic()<deadline:
            time.sleep(.05)
        if not server.started:
            raise RuntimeError("Model HTTP server failed readiness")

        def burst(users):
            tokens=[call("/api/session",post=True)["token"] for _ in range(users)]
            gate=threading.Barrier(users,timeout=10)
            def one(pair):
                i,token=pair
                question="shipping" if i%2==0 else "warranty"
                data={"request_id":"live-model-"+str(i).zfill(3),"question":question}
                gate.wait()
                started=time.perf_counter()
                answer=call("/api/chat",post=True,body=data,token=token)
                elapsed=(time.perf_counter()-started)*1000
                exact=answer==call("/api/chat",post=True,body=data,token=token)
                valid=question in {x["id"] for x in answer["sources"]} and exact
                return {"mode":answer["mode"],"correct_and_replay":valid,"ms":round(elapsed,2)}
            with ThreadPoolExecutor(max_workers=users) as pool:
                rows=list(pool.map(one,enumerate(tokens)))
            timings=sorted(r["ms"] for r in rows)
            modes={mode:sum(r["mode"]==mode for r in rows) for mode in sorted({r["mode"] for r in rows})}
            return {"users":users,"modes":modes,"correct_and_replay":sum(r["correct_and_replay"] for r in rows),
                    "p50_ms":statistics.median(timings),"p95_ms":timings[(95*len(timings)+99)//100-1],"rows":rows}

        strict=burst(2)
        mixed=burst(8)
        report["strict_two_clients"]=strict
        report["eight_client_backpressure"]=mixed
        save()
        if quality["passed"]!=quality["cases"]:
            raise RuntimeError("Strict real-model quality regression failed")
        if strict["correct_and_replay"]!=2 or strict["modes"]!={"ollama":2}:
            raise RuntimeError("Strict two-client real inference failed")
        if mixed["correct_and_replay"]!=8 or mixed["modes"].get("ollama",0)<1:
            raise RuntimeError("Mixed inference/fallback service failed")
        if any(key not in ("ollama","fallback_busy") for key in mixed["modes"]):
            raise RuntimeError("Unexpected model provider failure during mixed load")
    finally:
        server.should_exit=True
        thread.join(timeout=15)
        if thread.is_alive(): raise RuntimeError("Model HTTP server failed shutdown")


if __name__=="__main__":
    main()
