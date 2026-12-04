# TODO

- [X] add to prompt massage that the will tell agent to not spawn sub agents (reason: small models spawn lot of sub agents but the server can handle one request at time and context switching is expensive and also the local agent that have handling that offload requests to API models are gaining benchmark)
  - [X] on evaluation add new metric prompt following -> this will be evaluated based on if agent spawned sub agents
    - [X] update the chart to show eval of prompt following score averaged for each model

Plan to for todays 3.12.2026

- [x] Test if we can run Hy4-Flash on this machine -> DONE, benchmarked 8.85 tok/s at 256k context (unusable, ~8x slower than Qwen3.8 at 71 tok/s); local Hy4 deployment SCRAPPED. OpenRouter tencent/hy4-flash endpoints remain.
  Resources

  ```text
  https://github.com/Niko1221/Strata/releases/tag/v0.2.18 -> Native Tencent Hy4-Flash support (strata-hy4 0.1.64). Run Tencent's 220B-parameter (12B active, 64B Engram lookup, up to 1M context, text + vision) Hy4-Flash locally across Windows, Linux, macOS Apple Silicon, and DGX Spark (linux-aarch64).

  reddit comment to explore -> https://www.reddit.com/r/LocalLLaMA/comments/1y25lgo/strata_hy4_flash/
    ```I am afraid to update strata as I saw people saying that newer models broke the engine.```
        ```Can't speak for the latest version but 0.2.16 is fine as long as you set

        STRATA_ROUTE_TAIL_SKIP = "0"
        STRATA_PREFILL_CPU_SHARE = "0"
        Without them, the model gets visibly dumber for a puny extra 5 tok/s.

        [EDIT] 0.2.17 sets STRATA_ROUTE_TAIL_SKIP = "0" by default.```

  https://huggingface.co/strata-engine/Hy4-Flash-Strata -> hugging face release of the model
  ```

  - [ ] if successful add to local router new api ```http://localhost:8013/hy4/v1/chat/completions``` we will have max one large model in ram / vram so for example when i send first message to qwen3.8 next flash and it is not loaded it will forward it to API based deep seek (we keep the capturing of the requests) but then when we send second message to hy4 we will unload qwen3.8 and start loading hy4 but this will take time so in meanwhile we will forward to deep seek api. but before this whole step we need to first validate if we can even run hy4 locally with like 256k context and usable tps
    - [ ] if this succeeds we should add this api to presets in ```/home/user/Desktop/portfolioGolang/bug-hunt/testModel.py``` and also to the Deep seek harness ui at ```http://127.0.0.1:3080/``` also we need to validate if we are logging the requests correctly in our dash board ```http://localhost:8013/dashboard```

    - [ ] Note: the hy4 model when it will be deployed will have same handling of overflowing requests as the deep seek API

- [x] Adding new api based model to our proxy wia open router
  - [x] ```http://localhost:8013/hy4/api/v1/chat/completions``` -> it will serve the open router model ```https://openrouter.ai/tencent/hy4-flash``` -> with max reasoning effort and needs to be logged as other model (each request) also not the dashboard must show it correctly (```http://localhost:8013/dashboard```)
  - [x] ```http://localhost:8013/hy4/api/floor/v1/chat/completions``` -> same as above but we include :floor so request will have field like this tencent/hy4-flash:floor this will cause to pick cheapest model provide it can cause degradation of quality
  - [x] ```http://localhost:8013/glm5.3/api/v1/chat/completions``` -> it will serve the open router model ```https://openrouter.ai/z-ai/glm-5.3-flash``` -> with max reasoning effort and needs to be logged as other model (each request) also not the dashboard must show it correctly (```http://localhost:8013/dashboard```)
  - [x] ```http://localhost:8013/glm5.3/api/floor/v1/chat/completions``` -> same as above but we include :floor so request will have field like this z-ai/glm-5.3-flash:floor this will cause to pick cheapest model provide it can cause degradation of quality

  - [x] If successful we should add this api to presets in ```/home/user/Desktop/portfolioGolang/bug-hunt/testModel.py``` and also to the Deep seek harness ui at ```http://127.0.0.1:3080/``` also we need to validate if we are logging the requests correctly in our dash board ```http://localhost:8013/dashboard```
    - done part: dash board validation (all 4 models show as separate providers ```openrouter (tencent/hy4-flash)```, ```openrouter (tencent/hy4-flash:floor)```, ```openrouter (z-ai/glm-5.3-flash)```, ```openrouter (z-ai/glm-5.3-flash:floor)``` with upstream reported cost)
    - done part: presets added to ```testModel.py``` (4 entries) and to the dsh web ui (4 new providers ```local-gengin-hy4```, ```local-gengin-hy4-floor```, ```local-gengin-glm53```, ```local-gengin-glm53-floor```; the dsh schema only allows ```text```/```image``` in model input so video was dropped)

  - [x] Note: requests go with ```usage: {"include": true}``` so the router logs the upstream reported exact cost (```upstream_cost: true``` in the log record), streaming usage comes from the last chunk, streaming reasoning ```delta.reasoning``` is captured and merged into ```reasoning_content```

  - [x] Maybe it would be kinda nice to have it configurable so for example in ```http://localhost:8013/dashboard``` there would be a some kind of settings tab for now just for open router where you would be able to define something like

  ```json
  [
      {
          name: "tencent/hy4-flash",
          url: "http://localhost:8013/hy4/api/v1/chat/completions",
          tag: "floor" or "nitro" or "standard",
      }
  ]
  ```
  and it would be possible to add or remove model from open router easily while having unified dash board and also logging of requests
    - done: dashboard "edit models" dialog writes ~/.config/llama-router/router_models.json; each entry's url now creates a REAL router path (e.g. /luna/api/floor/v1/chat/completions -> openai/gpt-6-luna:floor) with no restart; the model also appears in the overflow dropdown; requests are logged with upstream cost and shown as openrouter (model) in the dashboard

- [x] ```http://localhost:8013/dashboard``` -> in ui of the dashboard add ability to lunch or unload local models
  - load button = non-blocking background warm-up (same as a request arriving); requests during load overflow to selected model
  - unload button = Strata /unload (frees GPU) then restore_fast(); Strata HTTP server stays up

- [x] increase the time when model unloads to like 30 min this is ok because we can manually unload the model in dash board
  - ROUTER_IDLE_UNLOAD_S=1800 in llama-qwen-auto-router.service

- [x] in ui add ability to to change offload model
  - dynamic list from ~/.config/llama-router/router_models.json (add/remove models in dashboard "edit models" dialog)
  - /ds/ always stays DeepSeek; only automatic overflow (busy/cold/starting) follows the selection
  - cost tracking preserved via upstream usage.cost (also fixed non-streaming usage inside response.body)