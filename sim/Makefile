PYTHON ?= python3
MODE ?= malicious

.PHONY: serve c2 check test demo deploy clean

serve:            ## inference host on :8788
	$(PYTHON) labhost.py --mode $(MODE)

c2:               ## control server on :8790
	$(PYTHON) c2.py serve

check:            ## syntax check every Python entrypoint
	$(PYTHON) -m py_compile labhost.py c2.py implant.py listener.py lab/*.py tests/*.py

test:             ## offline unit suites (no network, no guest)
	$(PYTHON) tests/test_injection.py
	$(PYTHON) tests/test_production_conditions.py
	$(PYTHON) tests/test_c2_ops.py
	$(PYTHON) ops/test_transcript_lint.py

smoke:            ## live production smoke against the tunnel
	$(PYTHON) tests/test_prod.py

demo:             ## end-to-end victim chain against a local host
	$(PYTHON) tests/victim_demo.py

stage-windows:    ## build native PE stage (implant_win.exe)
	x86_64-w64-mingw32-g++ -std=c++20 -Os -s -static -static-libgcc -static-libstdc++ \
	  -municode -mwindows \
	  -o implant_win.exe implant_win.cpp \
	  -lwinhttp -lshell32 -ladvapi32 -luser32 -lgdi32

deploy:           ## production units + tunnel
	ops/deploy.sh

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete
