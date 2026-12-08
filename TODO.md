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

- [x] explore possible to run unsloth/Qwen4-35B-A3B-GGUF locally on just 3060 wia using same trick that strata uses to serve qwen3.8 Next Flash
  - [x] test and benchmark the model if we can fit it optimally it for 3060 with 256k context and maximum tps while not using like super low quant that often have issues with repeating it self -> YES, works on the 3060 with 256k context via Strata (engine 0.1.73 from PR #7774, UD-Q4_K_M + MTP drafter)
  - results on 3060 (repo bench, suite 1): chat decode 23.6 tok/s (23-30), first token 1.49 s, 4K prefill 384 tok/s, 16K prefill 419 tok/s, agent turn first token 19.2 s median, agent cache hit 70.7%, VRAM 10.9 GiB, expert cache 2528 of 10240 slots, 76% decode hit rate
  - vs llama.cpp on the same card: prefill 419 vs 80 tok/s (5x better), decode 23.6 vs 34-38 (slightly worse) -> Strata wins for agent work
  - setup: source /media/user/2TB/strata-qwen4 (PR #7774 head, main refuses qwen4exp), engine /media/user/2TB/strata-qwen4-engine, work /media/user/2TB/strata-qwen4-work, models /media/user/2TB/Qwen4-strata, config qwen4-35b-a3b.json, port 1301; the existing 0.1.38 install serving Qwen3.8 was not touched
  - gotchas: make_profile.py emits a 48x256 profile that q4_lite rejects, must be re-ranked to 40x256 / 10240 pairs / 81944 bytes; --kv-resident must stay 4096; UD-IQ3_S shard 2 downloaded earlier was corrupt (right size, wrong hash) which made the model repeat `////`

- [ ] Qwen4 as the small-model replacement (chat + FIM on one port, same role as Ornith on 8030)
  - [x] chat: works through Strata on the 3060, 256k ctx, 23.6 tok/s decode, 419 tok/s prefill, coexists with Qwen3.8 on the 3090
  - [x] FIM: test if usable -> works but too slow for autocomplete; see numbers below
  - [ ] decision needed before building the router profile
  - FIM findings (20 real holes from testcorpus, `~/Desktop/fimTester` bench):
    - native FIM tokens are in the vocab (`<|fim_prefix|>` 248060, `<|fim_middle|>` 248061, `<|fim_suffix|>` 248062) but Strata's chat template always wraps the request, and control-token text inside a message is encoded as plain text -> `<|fim_prefix|>` becomes a chat question and the model answers conversationally. Strata has a raw `/completion` path only for the hy4-flash engine.
    - working workaround: system "reply with only the code" + user `prefix + <CURSOR> + suffix` + **empty assistant message as the last turn** + `enable_thinking: false`
    - result: exact 20%, partial 60%, median 8.9 s, p90 14 s, never empty
    - `enable_thinking: true` gives better code but 12-35 s and the reasoning eats the token budget
    - streaming ignores `enable_thinking` and inlines reasoning into content -> must use non-streaming
    - verdict: 5-16 s is fine for a manually triggered block fill, too slow for per-keystroke autocomplete (Ornith does 0.26-3 s)
  - [x] re-test on the 3090 (the "small model moves to the fast card when Qwen3.8 is not loaded" logic) -> CONFIRMED, this is the configuration that works
    - same server and config, only `"gpu": 1`: expert cache 2528 -> 8381 of 10240 pairs, VRAM 10.9 -> 23.1 GiB
    - FIM 5.97 s -> 0.47 s (prefill 4.04 -> 0.26 s, decode 2.11 -> 0.20 s), a 12.7x speedup
    - 20-sample eval on the 3090: median 0.6 s, p90 1.4 s, min 0.3 s, max 1.5 s, exact 15%, partial 70%, never empty -> competitive with Ornith
    - tuning that no longer matters once prefill is fast: prompt 600 vs 2500 chars, max_tokens 96 vs 384; `stop: ["```"]` is worth ~0.1-0.2 s and slightly fewer bad fills
    - best FIM request: system "reply with only the code" + user `prefix[-2500:] + <CURSOR> + suffix[:1200]` + empty assistant prefill + `enable_thinking: false` + `max_tokens 96` + `stop ["```"]`
    - cost: ~60 s cold load and 23 GiB VRAM, so Qwen3.8 cannot coexist in this mode (its min_free_vram_mib 14000 gate correctly refuses)

## Router and FIM ordering

Plan lives in [fimTester/ROUTER_PLAN.md](../fimTester/ROUTER_PLAN.md).

- [ ] reorder `/infill` by placement: fast mode Ornith, qwen4, drop; shared mode qwen4, Ornith as recovery, drop
  - Ornith judge 5.03, qwen4 2.82 on the same 425 holes, so the better model should get the keystroke
  - costs: buffer the Ornith leg so it can fail over, merge `prompt` into `input_prefix` (the 8031 proxy ignores it), two new log reasons
- [ ] wire Qwen2.5-Coder-3B full FT on CPU as a candidate between Ornith and qwen4
  - judge 5.00 at 440 holes, 4.33 s median on a 3060, so CPU timing still unknown
  - useful because it keeps the 3060 free in shared mode
- [ ] Ornith and qwen4 cannot share the 3060 (11.5 + 10.9 GB), so shared mode has no real Ornith fallback
- [ ] re-run the 425-hole suite through `:8013/infill` after the reorder and compare against 5.03 and 2.82
    - so Qwen4 plays BOTH small-model roles: fast mode on the 3090 (best quality, 0.6 s FIM) and companion on the 3060 while Qwen3.8 holds the 3090 (slow 9 s FIM)