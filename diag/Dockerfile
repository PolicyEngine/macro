FROM python:3.12-slim
RUN apt-get update -qq && apt-get install -y -qq git ca-certificates >/dev/null
RUN pip install -q numpy==2.5.5 scipy==1.18.1 pandas==3.1.2 matplotlib openpyxl requests click "mcp[cli]==1.30.0" starlette==1.10.0 sse-starlette==3.8.0 uvicorn==0.57.0 "policyengine[models]==6.11.1" policyengine-us==2.2.1 policyengine-uk==2.151.0 policyengine-core==3.33.3 "us-hank-model @ https://github.com/PolicyEngine/us-hank-model/archive/ad50d1363ea071c4bfabc3c0a9d911fce88fdf7d.tar.gz"
RUN set -e; mkdir /m; for x in obr-macroeconomic-model:d3d5f96a12e0908ed748582f2765f7bc707f84bb boe-var-model:03980564958f3d1acec24c47c1f82dcd238a3013 us-frb-model:fbc39f75c6ffaf53bb18b553b46e5079d9f6d4bd; do r=${x%%:*}; git init -q /m/$r; git -C /m/$r fetch -q --depth 1 https://github.com/PolicyEngine/$r ${x##*:}; git -C /m/$r checkout -q FETCH_HEAD; done
COPY integration /m/macro/integration
RUN pip install -q -e /m/obr-macroeconomic-model -e /m/boe-var-model -e /m/us-frb-model -e /m/macro/integration && pip install -q modal
COPY diag /diag
