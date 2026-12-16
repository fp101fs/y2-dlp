################################################################################
# Noto Sans Symbols 2 2.008: Reborn's runtime fallback for dingbats,
# arrows, shapes and other symbols (Y2Reborn #213). One unarchived TTF and
# its licence from google/fonts.
################################################################################
Y2_FONT_NOTO_SYMBOLS2_VERSION = 5026800714d07231937d92eb4cceabf06e05d74e
Y2_FONT_NOTO_SYMBOLS2_SITE = https://raw.githubusercontent.com/google/fonts/$(Y2_FONT_NOTO_SYMBOLS2_VERSION)/ofl/notosanssymbols2
Y2_FONT_NOTO_SYMBOLS2_SOURCE = NotoSansSymbols2-Regular.ttf
Y2_FONT_NOTO_SYMBOLS2_EXTRA_DOWNLOADS = OFL.txt
Y2_FONT_NOTO_SYMBOLS2_LICENSE = OFL-1.1
Y2_FONT_NOTO_SYMBOLS2_LICENSE_FILES = OFL.txt

# The source is a font file, not an archive.
define Y2_FONT_NOTO_SYMBOLS2_EXTRACT_CMDS
	$(INSTALL) -m 0644 $(Y2_FONT_NOTO_SYMBOLS2_DL_DIR)/NotoSansSymbols2-Regular.ttf $(@D)/NotoSansSymbols2-Regular.ttf
	$(INSTALL) -m 0644 $(Y2_FONT_NOTO_SYMBOLS2_DL_DIR)/OFL.txt $(@D)/OFL.txt
endef

define Y2_FONT_NOTO_SYMBOLS2_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0644 $(@D)/NotoSansSymbols2-Regular.ttf \
		$(TARGET_DIR)/usr/share/fonts/noto-symbols2/NotoSansSymbols2-Regular.ttf
	$(INSTALL) -D -m 0644 $(@D)/OFL.txt \
		$(TARGET_DIR)/usr/share/fonts/noto-symbols2/OFL.txt
endef

$(eval $(generic-package))
