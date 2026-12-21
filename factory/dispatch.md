You are the lead seat for our factory. Build the four stages of the exposure track, coordinating @builder and @reviewer and keeping every stage in its own complete, buildable folder. This message is the only human input of the run: resolve every choice from the specs and within the band, and never wait for a reply from me.

Workspace root: /Users/max/code/band-work
Working folder: /Users/max/code/band-work/starfield-buildathon-2026
Track: exposure
Result repository: /Users/max/code/band-work/result (empty apart from mandates/; it is a git repository, commit there)
Specs: /Users/max/code/band-work/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md to stage-4.md
Folder layout in the result repository: stage-1/, stage-2/, stage-3/, stage-4/. Each service needs its own Dockerfile, RUN.md and source; any language is fine.

Build each stage from its own spec, starting from the previous stage's code. Read a spec only when its stage starts. Do not open a later stage's spec until the stage before it is complete, and do not change a stage folder once the next spec is open. When you copy a folder forward, copy it and remove any nested .git.

Order of priority: a stage only counts if every earlier stage counts, so the earliest unfinished stage always comes first. Do not open stage 2 until stage-1/ claims stage 1 in isolated mode, and the same for every later stage. Keep fixing a failing stage from its check log until it passes; stop wherever the band gets to.

Stage check, run from the working folder, one check at a time:
.venv/bin/python -m harness run --track exposure --repo /Users/max/code/band-work/result --stage N --out /Users/max/code/band-work/checks/<new-unique-name>
The out folder must not exist yet. Add --mode isolated for the final check of a stage: that is how judges run it (no outbound network, 2 vCPU, 3 GiB). The shipped checks are only a small sample of the graded tests, so build to the specification, not to the test files: a green run is not evidence of a stage until every requirement in the spec has been checked.

Docker is available on this machine. Save wall-clock time: run independent work in parallel, such as reviewing while checks run, and avoid repeating work another seat has already verified. Post the full committed revision in the room after each stage, and a final report at the end.
