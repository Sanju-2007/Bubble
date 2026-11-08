"""Unit tests for Prixy Apple Music integration and media actions."""

import unittest

from prixy.actions.base import ActionContext
from prixy.integrations.music.actions import (
    GetNowPlayingAction,
    LikeMusicAction,
    MusicControlAction,
    PlayMusicAction,
    SetMusicPlaybackModeAction,
)
from prixy.integrations.music.base import PlaybackState
from prixy.integrations.music.macos_music import MacOSAppleMusicAdapter


class TestAppleMusicAdapter(unittest.IsolatedAsyncioTestCase):
    """Test suite for Apple Music adapter commands and state management."""

    async def asyncSetUp(self) -> None:
        self.adapter = MacOSAppleMusicAdapter(mock_mode=True)
        self.play_action = PlayMusicAction(self.adapter)
        self.control_action = MusicControlAction(self.adapter)
        self.now_playing_action = GetNowPlayingAction(self.adapter)
        self.like_action = LikeMusicAction(self.adapter)
        self.mode_action = SetMusicPlaybackModeAction(self.adapter)

    async def test_playback_controls(self) -> None:
        # 1. Pause
        res = await self.adapter.pause()
        self.assertTrue(res)
        track = await self.adapter.get_current_track()
        self.assertEqual(track.playback_state, PlaybackState.PAUSED)

        # 2. Resume / Play
        res = await self.adapter.play()
        self.assertTrue(res)
        track = await self.adapter.get_current_track()
        self.assertEqual(track.playback_state, PlaybackState.PLAYING)

        # 3. Toggle
        await self.adapter.toggle_play_pause()
        track = await self.adapter.get_current_track()
        self.assertEqual(track.playback_state, PlaybackState.PAUSED)

    async def test_volume_clamping(self) -> None:
        await self.adapter.set_volume(150)
        track = await self.adapter.get_current_track()
        self.assertEqual(track.volume, 100)

        await self.adapter.set_volume(-20)
        track = await self.adapter.get_current_track()
        self.assertEqual(track.volume, 0)

        await self.adapter.set_volume(65)
        track = await self.adapter.get_current_track()
        self.assertEqual(track.volume, 65)

    async def test_play_music_action_with_query(self) -> None:
        ctx = ActionContext()
        res = await self.play_action.execute({"query": "Blinding Lights"}, ctx)
        self.assertTrue(res.success)
        self.assertIn("Blinding Lights", res.message)

        track = await self.adapter.get_current_track()
        self.assertEqual(track.title, "Blinding Lights")
        self.assertEqual(track.playback_state, PlaybackState.PLAYING)

    async def test_play_playlist_action(self) -> None:
        ctx = ActionContext()
        res = await self.play_action.execute({"query": "Deep Focus", "category": "playlist"}, ctx)
        self.assertTrue(res.success)
        self.assertIn("Deep Focus", res.message)

        track = await self.adapter.get_current_track()
        self.assertEqual(track.album, "Deep Focus")

    async def test_control_music_action(self) -> None:
        ctx = ActionContext()

        # Pause
        res_pause = await self.control_action.execute({"command": "pause"}, ctx)
        self.assertTrue(res_pause.success)
        self.assertEqual(res_pause.message, "Music paused.")

        # Volume change
        res_vol = await self.control_action.execute({"command": "set_volume", "volume": 80}, ctx)
        self.assertTrue(res_vol.success)
        self.assertEqual(res_vol.data["volume"], 80)

    async def test_get_now_playing_action(self) -> None:
        ctx = ActionContext()
        res = await self.now_playing_action.execute({}, ctx)
        self.assertTrue(res.success)
        self.assertIn("Starboy", res.message)
        self.assertEqual(res.data["artist"], "The Weeknd")

    async def test_like_music_action(self) -> None:
        ctx = ActionContext()
        res = await self.like_action.execute({}, ctx)
        self.assertTrue(res.success)
        self.assertIn("Loved", res.message)

    async def test_set_playback_mode_shuffle_and_repeat(self) -> None:
        ctx = ActionContext()
        # Shuffle on, repeat all
        res = await self.mode_action.execute({"shuffle": True, "repeat": "all"}, ctx)
        self.assertTrue(res.success)
        self.assertIn("shuffle on", res.message)
        self.assertIn("repeat all", res.message)

        # Shuffle off, repeat one
        res2 = await self.mode_action.execute({"shuffle": False, "repeat": "one"}, ctx)
        self.assertTrue(res2.success)
        self.assertIn("shuffle off", res2.message)
        self.assertIn("repeat one", res2.message)

        # Repeat off only
        res3 = await self.mode_action.execute({"repeat": "off"}, ctx)
        self.assertTrue(res3.success)
        self.assertIn("repeat off", res3.message)


if __name__ == "__main__":
    unittest.main()

