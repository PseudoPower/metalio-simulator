IDF_TOOLS_PATH ?= $(HOME)/esp/tools-6.1
IDF_PYTHON_ENV_PATH ?= $(IDF_TOOLS_PATH)/python_env/idf6.1_py3.12_env
PYTHON ?= $(if $(wildcard $(IDF_PYTHON_ENV_PATH)/bin/python),$(IDF_PYTHON_ENV_PATH)/bin/python,python3)
BUILD ?= ../weread-firmware/build/470-reader
ESP_EMU_PATH ?= $(CURDIR)/.tools/esp-emu
export IDF_TOOLS_PATH ESP_EMU_PATH

.PHONY: capture baseline setup test
capture baseline: setup
	"$(PYTHON)" capture.py $@ --build "$(BUILD)"

setup:
	@test -x "$(ESP_EMU_PATH)" || sh install-emu.sh

test:
	"$(PYTHON)" -m unittest discover -s tests -v

.PHONY: live fresh smoke weread wire
fresh: WINDOW_ARGS = --fresh
weread: WINDOW_ARGS = --stay
live fresh: setup wire
	"$(PYTHON)" live.py --build "$(BUILD)" $(WINDOW_ARGS)

smoke weread: setup wire
	"$(PYTHON)" smoke.py --build "$(BUILD)" $(WINDOW_ARGS)

wire: .tools/esp_wire.py

.tools/esp_wire.py:
	@mkdir -p .tools
	@set -eu; tmp=$$(mktemp .tools/esp_wire.XXXXXXXX); \
	trap 'rm -f "$$tmp"' EXIT; \
	curl -fsSL --proto '=https' --retry 2 \
	  https://raw.githubusercontent.com/espressif/esp-emulator/v1.6.0/tools/cosim_tcp/wire.py -o "$$tmp"; \
	echo "964a8ec72a1de97f5241af383a7dc85425f7357885f45a99692264c1b7a0f4e0  $$tmp" | shasum -a 256 -c -; \
	mv "$$tmp" $@
