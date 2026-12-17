"""yt-dlp plugin: y2-dlp's tags (`--use-postprocessor Y2Meta:when=pre_process`).

Runs before the file name is chosen and before the thumbnail is fetched, so
the output folder, the tags from --embed-metadata and the cover from
--embed-thumbnail all use it. The rules live in y2_dlp/metadata.py (title)
and y2_dlp/lookup.py (iTunes, 0.2.4; off when Y2_DLP_ONLINE_TAGS=0), both
unit-tested; y2-dlp puts its own directory on yt-dlp's plugin and module path.
"""

from yt_dlp.postprocessor.common import PostProcessor

try:
    from y2_dlp.metadata import music_metadata
except ImportError:  # y2-dlp not on the path: leave yt-dlp's metadata alone
    music_metadata = None

try:
    from y2_dlp.lookup import online_enabled, online_metadata
except ImportError:  # an older y2_dlp without lookup.py
    online_metadata = None


class Y2MetaPP(PostProcessor):
    def run(self, info):
        if music_metadata is None:
            return [], info
        extra = {}
        if online_metadata is not None and online_enabled():
            try:
                extra, message = online_metadata(info)
            except Exception as exc:  # a lookup bug must never fail the download
                extra, message = {}, f"iTunes lookup skipped: {exc}"
            if message:
                self.to_screen(message)
        info.update(music_metadata(info))
        info.update(extra)
        return [], info
