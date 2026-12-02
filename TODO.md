# TODO

- [ ] add to prompt massage that the will tell agent to not spawn sub agents (reason: small models spawn lot of sub agents but the server can handle one request at time and context switching is expensive and also the local agent that have handling that offload requests to API models are gaining benchmark)
  - [ ] on evaluation add new metric prompt following -> this will be evaluated based on if agent spawned sub agents
    - [ ] update the chart to show eval of prompt following score averaged for each model
