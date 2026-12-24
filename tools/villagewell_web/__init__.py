"""The reader-facing web interface a hub serves to a phone on its own network.

Every byte of this interface is served by the hub. There is no CDN, no font host and no
package registry at read time, because at read time there is frequently no internet at all.
"""

CAPTIVE_PORTAL_API_SCHEMA = "application/captive+json"
DEFAULT_HOSTNAME = "enable-ai-hub.local"
DEFAULT_PORT = 8080
