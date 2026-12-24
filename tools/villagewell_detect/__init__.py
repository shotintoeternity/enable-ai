"""Hardware probing and llama.cpp backend selection for Village Well hubs.

Two halves, deliberately separated:

``probe``  looks at the machine and writes down what it finds, and makes no decisions.
``select`` takes that description and decides which backend to run, and touches no hardware.

The split is what makes the decision logic testable. A probe result is a JSON document, so
the selector can be run against a machine nobody in the project owns — which is most of the
supported matrix, and all of it until the hardware order arrives.
"""

__version__ = "0.1.0"

PROBE_SCHEMA = "enable-ai/probe/1"
SELECTION_SCHEMA = "enable-ai/selection/1"
