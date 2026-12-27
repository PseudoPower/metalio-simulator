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
