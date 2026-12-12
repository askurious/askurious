# Architecture

Three figures for people who run a server or change the code. They are drawn by
[tools/architecture_figures.py](../tools/architecture_figures.py) and carry no numbers that change with every pull
request; the rules behind them are in [CLAUDE.md](../CLAUDE.md).

## How a server runs

![The containers of a server behind nginx, the database, the volume with the files and the scripts on the host](architecture/operations.svg)

Each kind of visitor has an address of its own, and nginx lets through only the paths of that side. The two containers
of the participants (and, where the installation has them, the two of the interviewers) restart one after the other, so
a deploy shows nobody an error page; for that moment the container not yet restarted runs the old code against the new
schema, which is why every migration says whether it may roll. The services are those of
[deploy/docker/compose.yaml](../deploy/docker/compose.yaml); `transcribe` and the interviewers' containers are optional
(profiles), and a second brand on the same server brings services of its own that the figure leaves out.

## The layers of the app

![The steps of create_app and the layers pages, web layer, logic, computing core and models with their guard tests](architecture/layers.svg)

`create_app` only calls the steps of `app/factory/` in their order. Below that, a layer imports the ones under it and
never the other way round: a route reads the request, asks the logic and answers; what a field needs of the request
without being a page stands in `<name>_web.py`; the logic gets its values as arguments; the computing core knows
neither Flask nor the database. The tests on the right check these rules with every change. Where older code does not
keep to a rule yet, it is counted in a list that only shrinks.

## Work in the background

![Where a page leaves work for later and which container carries it out](architecture/background.svg)

No page starts a thread of its own: work that has to survive a restart is left in one of the durable places on the
left and picked up by the container named beside it. A new kind of work registers itself with
`background_jobs.register` and a page leaves it with `background_jobs.enqueue`
([app/background_jobs.py](../app/background_jobs.py)). The container `housekeeping` does what is due by the clock.
Administration › Background work shows all of it in one place.

## Changing the figures

After a change to the services of compose.yaml, the steps of `create_app` or the steps of the housekeeping round, run
`python tools/architecture_figures.py` and commit the files it writes.
[tests/platform/test_architecture_figures.py](../tests/platform/test_architecture_figures.py) fails while a service, a
step or a guard test is missing from a figure, or while the files differ from the script's output.
