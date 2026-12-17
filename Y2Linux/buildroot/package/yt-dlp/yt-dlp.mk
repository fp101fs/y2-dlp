################################################################################
#
# yt-dlp (platform-independent Python 3 zipapp)
#
################################################################################

YT_DLP_VERSION = 2026.12.12
YT_DLP_SITE = https://github.com/yt-dlp/yt-dlp/releases/download/$(YT_DLP_VERSION)
YT_DLP_SOURCE = yt-dlp
YT_DLP_LICENSE = Unlicense
YT_DLP_DEPENDENCIES = python3

# Source is a standalone executable zipapp, not a tarball.
define YT_DLP_EXTRACT_CMDS
	$(INSTALL) -m 0755 $(YT_DLP_DL_DIR)/$(YT_DLP_SOURCE) $(@D)/yt-dlp
endef

define YT_DLP_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/yt-dlp $(TARGET_DIR)/usr/bin/yt-dlp
endef

$(eval $(generic-package))
