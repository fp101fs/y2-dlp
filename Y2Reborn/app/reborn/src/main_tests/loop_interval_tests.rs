use super::main_loop_interval;
use std::time::Duration;

#[test]
fn screen_off_wakes_less_but_stays_responsive() {
    assert_eq!(
        main_loop_interval(false, false, false, false, Duration::ZERO, None),
        Duration::from_millis(250)
    );
    assert_eq!(
        main_loop_interval(true, true, false, false, Duration::ZERO, None),
        Duration::from_secs(1)
    );
    assert_eq!(
        main_loop_interval(false, true, false, false, Duration::from_millis(16), None),
        Duration::from_millis(18)
    );
    assert_eq!(
        main_loop_interval(false, true, false, false, Duration::from_millis(40), None),
        Duration::ZERO
    );
    // A glide keeps frames coming, even with nothing marked dirty yet
    // (Cover Flow measured ~10 fps without this), and the page flip paces
    // them rather than the calm 34-ms budget (27 fps measured on 24).
    assert_eq!(
        main_loop_interval(false, false, true, false, Duration::from_millis(6), None),
        Duration::from_millis(6)
    );
    assert_eq!(
        main_loop_interval(false, true, true, true, Duration::from_millis(16), None),
        Duration::ZERO
    );
    assert!(super::frame_gap(true) < Duration::from_micros(15_800));
    // Screen off never animates.
    assert_eq!(
        main_loop_interval(true, false, true, false, Duration::ZERO, None),
        Duration::from_secs(1)
    );
}

#[test]
fn a_film_between_two_pictures_is_looked_at_again_shortly_without_spinning() {
    // Nothing to draw yet (not dirty) and the frame gap long over: the loop waits a moment.
    assert_eq!(
        main_loop_interval(false, false, true, true, Duration::from_millis(40), None),
        Duration::from_millis(5)
    );
    // A new picture (dirty) is drawn at once.
    assert_eq!(
        main_loop_interval(false, true, true, true, Duration::from_millis(40), None),
        Duration::ZERO
    );
}

#[test]
fn dark_playback_wakes_twice_a_second_and_lit_playback_stays_quick() {
    assert_eq!(
        main_loop_interval(true, false, false, true, Duration::ZERO, None),
        Duration::from_millis(500)
    );
    // A dirty model or a glide changes nothing while dark.
    assert_eq!(
        main_loop_interval(true, true, true, true, Duration::ZERO, None),
        Duration::from_millis(500)
    );
    assert_eq!(
        main_loop_interval(false, false, false, true, Duration::ZERO, None),
        Duration::from_millis(50)
    );
}

#[test]
fn moving_pictures_wake_the_loop_when_their_next_frame_is_due() {
    // Paused with an animated skin: not the 250-ms tick but the sheet's next frame.
    assert_eq!(
        main_loop_interval(
            false,
            false,
            false,
            false,
            Duration::from_millis(10),
            Some(Duration::from_millis(66))
        ),
        Duration::from_millis(56)
    );
    // Playing: not the 50-ms tick either.
    assert_eq!(
        main_loop_interval(
            false,
            false,
            false,
            true,
            Duration::ZERO,
            Some(Duration::from_millis(34))
        ),
        Duration::from_millis(34)
    );
    // Overdue: at once.
    assert_eq!(
        main_loop_interval(
            false,
            false,
            false,
            false,
            Duration::from_millis(80),
            Some(Duration::from_millis(66))
        ),
        Duration::ZERO
    );
    // A slow sheet never slows a faster reason to wake.
    assert_eq!(
        main_loop_interval(
            false,
            false,
            false,
            true,
            Duration::ZERO,
            Some(Duration::from_millis(500))
        ),
        Duration::from_millis(50)
    );
    // Dark: nothing is drawn, so nothing is woken for.
    assert_eq!(
        main_loop_interval(
            true,
            false,
            false,
            false,
            Duration::ZERO,
            Some(Duration::from_millis(34))
        ),
        Duration::from_secs(1)
    );
}
