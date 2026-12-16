################################################################################
#
# y2-dlp: background audio downloader daemon & LAN companion UI
#
################################################################################

Y2_DLP_SITE = $(BR2_EXTERNAL_Y2LINUX_PATH)/../y2-dlp
Y2_DLP_SITE_METHOD = local
Y2_DLP_LICENSE = MIT
Y2_DLP_DEPENDENCIES = python3 yt-dlp

define Y2_DLP_INSTALL_TARGET_CMDS
	$(INSTALL) -d $(TARGET_DIR)/usr/lib/y2-dlp/y2_dlp
	$(INSTALL) -m 0644 $(@D)/y2_dlp/*.py $(TARGET_DIR)/usr/lib/y2-dlp/y2_dlp/
	$(INSTALL) -D -m 0755 $(@D)/y2-dlp-daemon $(TARGET_DIR)/usr/bin/y2-dlp-daemon
	$(INSTALL) -D -m 0755 $(@D)/y2-dlp $(TARGET_DIR)/usr/bin/y2-dlp
endef

define Y2_DLP_INSTALL_INIT_SYSV
	$(INSTALL) -D -m 0755 $(Y2_DLP_PKGDIR)/S85y2-dlp \
		$(TARGET_DIR)/etc/init.d/S85y2-dlp
endef

$(eval $(generic-package))
