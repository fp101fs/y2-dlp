################################################################################
# Noto Sans Symbols 2.003: Reborn's runtime fallback for technical,
# musical and other symbols (Y2Reborn #213). One unarchived TTF and its
# licence from google/fonts.
################################################################################
Y2_FONT_NOTO_SYMBOLS_VERSION = 5026800714d07231937d92eb4cceabf06e05d74e
Y2_FONT_NOTO_SYMBOLS_SITE = https://raw.githubusercontent.com/google/fonts/$(Y2_FONT_NOTO_SYMBOLS_VERSION)/ofl/notosanssymbols
Y2_FONT_NOTO_SYMBOLS_SOURCE = NotoSansSymbols%5Bwght%5D.ttf
Y2_FONT_NOTO_SYMBOLS_EXTRA_DOWNLOADS = OFL.txt
Y2_FONT_NOTO_SYMBOLS_LICENSE = OFL-1.1
Y2_FONT_NOTO_SYMBOLS_LICENSE_FILES = OFL.txt

# The source is a font file, not an archive.
define Y2_FONT_NOTO_SYMBOLS_EXTRACT_CMDS
	$(INSTALL) -m 0644 $(Y2_FONT_NOTO_SYMBOLS_DL_DIR)/NotoSansSymbols%5Bwght%5D.ttf $(@D)/NotoSansSymbols.ttf
	$(INSTALL) -m 0644 $(Y2_FONT_NOTO_SYMBOLS_DL_DIR)/OFL.txt $(@D)/OFL.txt
endef

define Y2_FONT_NOTO_SYMBOLS_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0644 $(@D)/NotoSansSymbols.ttf \
		$(TARGET_DIR)/usr/share/fonts/noto-symbols/NotoSansSymbols.ttf
	$(INSTALL) -D -m 0644 $(@D)/OFL.txt \
		$(TARGET_DIR)/usr/share/fonts/noto-symbols/OFL.txt
endef

$(eval $(generic-package))
