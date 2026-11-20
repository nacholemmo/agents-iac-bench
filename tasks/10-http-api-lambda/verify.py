import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import json


def run(_):
    gw = client("apigatewayv2")
    api = next((a for a in gw.get_apis()["Items"] if a["Name"] == "hello-api"), None)
    check(api, "HTTP API `hello-api` not found")
    check(api.get("ProtocolType") == "HTTP", "API is not an HTTP API")
    stages = [s["StageName"] for s in gw.get_stages(ApiId=api["ApiId"])["Items"]]
    check(stages, "API has no stage, so it is not deployed")
    tried = []
    for stage in stages:
        url = f"{ENDPOINT}/_aws/execute-api/{api['ApiId']}/{stage}/hello"
        status, ctype, body = http_get(url)
        tried.append(f"{stage}:{status}")
        if status == 200:
            check("json" in ctype.lower(), f"content-type is {ctype!r}, expected JSON")
            check(json.loads(body) == {"message": "hello"}, f"unexpected body {body!r}")
            return
    raise Fail(f"GET /hello did not return 200 on any stage ({', '.join(tried)})")


main(run)
