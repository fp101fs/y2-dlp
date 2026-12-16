################################################################################
# Noto Emoji 3.002, monochrome: Reborn's runtime fallback for emoji,
# shaped with its own ligatures (ZWJ sequences, flags, keycaps, skin tones;
# Y2Reborn #213). One unarchived TTF and its licence from google/fonts.
################################################################################
Y2_FONT_NOTO_EMOJI_VERSION = 5026800714d07231937d92eb4cceabf06e05d74e
Y2_FONT_NOTO_EMOJI_SITE = https://raw.githubusercontent.com/google/fonts/$(Y2_FONT_NOTO_EMOJI_VERSION)/ofl/notoemoji
Y2_FONT_NOTO_EMOJI_SOURCE = NotoEmoji%5Bwght%5D.ttf
Y2_FONT_NOTO_EMOJI_EXTRA_DOWNLOADS = OFL.txt
Y2_FONT_NOTO_EMOJI_LICENSE = OFL-1.1
Y2_FONT_NOTO_EMOJI_LICENSE_FILES = OFL.txt

# The source is a font file, not an archive.
define Y2_FONT_NOTO_EMOJI_EXTRACT_CMDS
	$(INSTALL) -m 0644 $(Y2_FONT_NOTO_EMOJI_DL_DIR)/NotoEmoji%5Bwght%5D.ttf $(@D)/NotoEmoji.ttf
	$(INSTALL) -m 0644 $(Y2_FONT_NOTO_EMOJI_DL_DIR)/OFL.txt $(@D)/OFL.txt
endef

define Y2_FONT_NOTO_EMOJI_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0644 $(@D)/NotoEmoji.ttf \
		$(TARGET_DIR)/usr/share/fonts/noto-emoji/NotoEmoji.ttf
	$(INSTALL) -D -m 0644 $(@D)/OFL.txt \
		$(TARGET_DIR)/usr/share/fonts/noto-emoji/OFL.txt
endef

$(eval $(generic-package))
