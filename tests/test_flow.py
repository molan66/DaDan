"""Offline replays with explicit time and fake action receipts."""

from unittest import TestCase

from dadan.flow import Flow


class Replay(TestCase):
    def setUp(self):
        self.flow = Flow()
        self.flow.start()
        self.settings = {}
        self.snapshot = dict(connected=True, phase='Lobby', session_id='A',
                             ready_response='None', ready_seconds=0, current=0,
                             bench=[], locked=False, queue_id=450, allow_subset=False)

    def tick(self, now, phase=None, **changes):
        if phase:
            changes['phase'] = phase
        self.snapshot.update(changes)
        return self.flow.tick(self.snapshot, self.settings, now)

    def manual(self, now, name, value=None):
        return self.flow.manual(name, value, self.snapshot, self.settings, now)

    def expect(self, actions, kind, target=0):
        self.assertEqual([a['kind'] for a in actions], [kind])
        action = actions[0]
        self.assertEqual(action['target'], target)
        self.assertIsInstance(action['candidates'], list)
        return action

    def test_full_match_then_requeue(self):
        self.settings.update(preferred_champions=[7, 5, 9], auto_select_champion=True)
        self.assertEqual(self.tick(0), [])
        self.assertIn('1 秒', self.flow.view(1.1)['countdown'])
        queue = self.expect(self.tick(2), 'queue')
        self.assertEqual(self.tick(2), [])
        self.flow.result(queue, 'ok', 2.1)
        self.assertEqual(self.tick(3), [])
        self.assertEqual(self.tick(4, 'Matchmaking'), [])
        self.assertEqual(self.tick(8, 'ReadyCheck'), [])
        accept = self.expect(self.tick(9), 'accept')
        self.flow.result(accept, 'ok', 9.1)
        self.assertEqual(self.tick(10), [])
        pick = self.expect(self.tick(11, 'ChampSelect'), 'pick')
        self.assertEqual(pick['candidates'], [7, 5, 9])
        self.flow.result(pick, 'ok', 11.1)
        swap = self.expect(self.tick(12, locked=True, current=9, bench=[1, 5]), 'swap', 5)
        self.flow.result(swap, 'ok', 12.1)
        self.assertEqual(self.tick(12.2), [])  # still seeing the old snapshot
        better = self.expect(self.tick(13, current=5, bench=[9, 7]), 'swap', 7)
        self.flow.result(better, 'ok', 13.1)
        self.assertEqual(self.tick(14, current=7, bench=[5, 9]), [])
        self.assertEqual(self.tick(40, 'InProgress'), [])
        honor = self.expect(self.tick(800, 'WaitingForStats'), 'honor')
        self.flow.result(honor, 'ok', 800.1)
        self.assertEqual(self.tick(801, 'PreEndOfGame'), [])
        back = self.expect(self.tick(802, 'EndOfGame'), 'return')
        self.flow.result(back, 'ok', 803)
        self.assertEqual(self.tick(805), [])
        self.assertEqual(self.tick(806, 'Lobby'), [])
        self.expect(self.tick(808), 'queue')

    def test_stop_cancels_only_our_confirmed_search(self):
        self.settings.update(auto_queue_delay=0)
        for result in ['failed', 'unknown', 'skip', 'ok']:
            with self.subTest(result=result):
                self.flow.start()
                queue = self.expect(self.tick(0, 'Lobby'), 'queue')
                self.flow.result(queue, result, 0)
                self.assertEqual(self.tick(1, 'Matchmaking', session_id='B'), [])
                self.assertEqual([a['kind'] for a in self.flow.stop()],
                                 ['cancel_queue'] if result == 'ok' else [])
                self.assertEqual(self.flow.stop(), [])
                self.assertFalse(self.flow.view(2)['running'])
                self.assertEqual(self.tick(3, 'Lobby'), [])
                self.assertEqual(self.manual(4, 'accept'), [])

    def test_queue_ownership_ends_after_match(self):
        self.settings.update(auto_queue_delay=0)
        self.flow.result(self.expect(self.tick(0), 'queue'), 'ok', 0)
        self.tick(1, 'Matchmaking')
        self.tick(2, 'ReadyCheck')
        self.tick(3, 'ChampSelect')
        self.tick(4, 'Matchmaking')
        self.assertEqual(self.flow.stop(), [])

    def test_native_search_and_non_host_do_not_spam(self):
        self.settings.update(auto_queue_delay=0)
        self.assertEqual(self.tick(0, searching=True), [])
        self.assertEqual(self.tick(1, 'Matchmaking'), [])
        self.assertEqual(self.flow.stop(), [])
        self.flow.start()
        queue = self.expect(self.tick(2, 'Lobby', searching=False), 'queue')
        self.flow.result(queue, 'failed', 2)
        self.assertEqual(self.tick(300), [])
        self.assertEqual(self.flow.stop(), [])

    def test_disabled_countdowns_cannot_fire_or_leak(self):
        self.settings['auto_honor'] = False
        for phase, switch in [('Lobby', 'auto_queue'), ('ReadyCheck', 'auto_accept'),
                              ('EndOfGame', 'auto_play_again')]:
            with self.subTest(phase=phase):
                self.assertEqual(self.tick(0, phase), [])
                self.assertTrue(self.flow.view(0)['countdown'])
                self.settings[switch] = False
                self.assertEqual(self.tick(3), [])
                self.assertFalse(self.flow.view(3)['countdown'])
                self.settings[switch] = True
                self.assertEqual(self.tick(4), [])
                self.assertEqual(self.tick(8, 'InProgress'), [])
                self.assertFalse(self.flow.view(8)['countdown'])

    def test_decline_wins_even_on_accept_deadline(self):
        self.tick(0, 'ReadyCheck')
        decline = self.expect(self.manual(1, 'decline'), 'decline')
        self.assertTrue(decline['manual'])
        self.assertTrue(self.flow.view(1)['paused'])
        self.flow.result(decline, 'failed', 1)
        self.assertEqual(self.tick(2), [])
        self.assertEqual(self.tick(3, 'Lobby'), [])
        self.assertEqual(self.tick(6), [])
        self.manual(7, 'resume')
        self.assertFalse(self.flow.view(7)['paused'])
        self.assertEqual(self.tick(7), [])
        self.expect(self.tick(9), 'queue')

    def test_native_decline_survives_disconnect_and_lobby_until_new_search(self):
        self.tick(0, 'ReadyCheck')
        self.assertEqual(self.tick(1, ready_response='Declined'), [])
        self.assertTrue(self.flow.view(1)['paused'])
        self.assertEqual(self.tick(2, connected=False), [])
        self.assertEqual(self.tick(3, 'Lobby', connected=True), [])
        self.assertEqual(self.tick(40), [])
        self.assertTrue(self.flow.view(40)['paused'])
        self.tick(41, 'Matchmaking')
        self.assertFalse(self.flow.view(41)['paused'])
        self.tick(42, 'ReadyCheck', ready_response='None')
        self.expect(self.tick(43), 'accept')

    def test_manual_reversal_and_obsolete_receipts(self):
        self.settings['auto_accept_delay'] = 0
        auto = self.expect(self.tick(1, 'ReadyCheck'), 'accept')
        refusal = self.expect(self.manual(2, 'decline'), 'decline')
        self.flow.result(auto, 'ok', 3)
        self.assertTrue(self.flow.view(3)['paused'])
        self.flow.result(refusal, 'ok', 4)
        self.tick(5, ready_response='Declined')
        accept = self.expect(self.manual(6, 'accept'), 'accept')
        self.flow.result(accept, 'ok', 6)
        self.assertEqual(self.tick(7), [])
        self.assertFalse(self.flow.view(7)['paused'])
        self.assertEqual(self.tick(8, ready_response='Accepted'), [])
        self.assertEqual(self.tick(9, ready_response='Declined'), [])
        self.assertTrue(self.flow.view(9)['paused'])

    def test_ready_state_and_observed_response_are_authoritative(self):
        self.settings['auto_accept_delay'] = 0
        self.assertEqual(self.tick(1, 'ReadyCheck', ready_state='Invalid'), [])
        self.assertEqual(self.manual(2, 'decline'), [])
        self.assertEqual(self.tick(3, ready_state='InProgress', ready_response='Accepted'), [])
        self.assertEqual(self.tick(4, ready_response='None'), [])
        self.expect(self.tick(5, session_id='new check'), 'accept')

    def test_accept_deadline_cap_retry_and_remaining_time(self):
        self.settings['auto_accept_delay'] = '99'
        self.assertEqual(self.tick(0, 'ReadyCheck'), [])
        self.assertEqual(self.tick(14.99), [])
        first = self.expect(self.tick(15), 'accept')
        self.flow.result(first, 'failed', 15)
        self.assertEqual(self.tick(15.99), [])
        retry = self.expect(self.tick(16), 'accept')
        self.flow.result(retry, 'unknown', 16)
        self.assertEqual(self.tick(17), [])
        self.assertEqual(self.tick(18, session_id='B', ready_seconds=3), [])
        self.expect(self.tick(20, ready_seconds=1), 'accept')

    def test_unlocked_candidates_start_with_preinput_without_mutation(self):
        original = ['7', None, 2, 2, -5, 0, 'bad', 4]
        self.settings.update(preferred_champions=original)
        self.assertEqual(self.tick(0, 'ChampSelect'), [])
        self.assertEqual(self.manual(1, 'bench', 2), [])
        self.settings['auto_select_champion'] = True
        pick = self.expect(self.tick(2), 'pick')
        self.assertEqual(pick['candidates'], [2, 7, 4])
        self.assertEqual(original, ['7', None, 2, 2, -5, 0, 'bad', 4])
        self.flow.result(pick, 'failed', 2)
        self.assertEqual(self.tick(4.99), [])
        retry = self.expect(self.tick(5), 'pick')
        self.flow.result(retry, 'ok', 5)
        self.assertEqual(self.tick(9), [])
        self.assertEqual(self.tick(10, locked=True, current=2, bench=[7]), [])

    def test_aram_fallback_without_candidates(self):
        self.settings.update(auto_select_champion=True)
        self.assertEqual(self.tick(0, 'ChampSelect', queue_id=420), [])
        self.settings['auto_pick_click_fallback'] = False
        self.assertEqual(self.tick(1, queue_id=2405), [])
        self.settings['auto_pick_click_fallback'] = True
        pick = self.expect(self.tick(2), 'pick')
        self.assertEqual(pick['candidates'], [])
        self.assertTrue(pick['fallback'])
        self.flow.result(pick, 'skip', 2)
        self.assertEqual(self.tick(3), [])
        self.expect(self.tick(5, queue_id=9999, allow_subset=True), 'pick')
        self.settings['preferred_champions'] = [5]
        normal = self.expect(self.tick(6, session_id='B', queue_id=420, allow_subset=False), 'pick')
        self.assertFalse(normal['fallback'])
        self.assertEqual(normal['candidates'], [5])

    def test_foreground_card_supports_both_hex_queues(self):
        self.settings.update(auto_select_champion=True,auto_pick_click_fallback=False,
                             foreground_card_click=True)
        for queue in (3270, 2400):
            with self.subTest(queue=queue):
                self.assertEqual(self.tick(0,'ChampSelect',session_id='hex-'+str(queue),
                                           queue_id=queue,allow_subset=True),[])
                self.assertEqual(self.tick(1.19),[])
                action=self.expect(self.tick(1.2),'pick')
                self.assertTrue(action['card_click'])
                self.assertTrue(action['foreground_card_click'])
                self.flow.result(action,'unknown',1.2)
                self.assertEqual(self.tick(2),[])

    def test_uncertain_preselection_completion_is_never_retried(self):
        self.settings.update(auto_select_champion=True,auto_pick_click_fallback=False,
                             preferred_champions=[27])
        action=self.expect(self.tick(0,'ChampSelect',queue_id=3270,allow_subset=True,
                                    current=27),'pick')
        self.assertTrue(action['preselected'])
        self.flow.result(action,'unknown',0)
        self.assertEqual(self.tick(10),[])

    def test_empty_pool_then_missing_preinput_yields_to_preferences(self):
        self.settings['preferred_champions'] = [2, 5]
        self.tick(0, 'ChampSelect', locked=True, current=5)
        self.assertEqual(self.manual(1, 'bench', 7), [])
        for when, pool in enumerate([[], None, [0, 'invalid']], 2):
            self.assertEqual(self.tick(when, bench=pool), [])
            self.assertEqual(self.flow.view(when)['preinput'], 7)
        self.expect(self.tick(5, bench=[2]), 'swap', 2)
        self.assertEqual(self.flow.view(5)['preinput'], 0)

    def test_unknown_swap_rechecks_then_retries_only_same_target(self):
        self.settings.update(auto_pick_champion=False, preferred_champions=[2])
        self.assertEqual(self.tick(0, 'ChampSelect', locked=True, current=1, bench=[2, 3]), [])
        first = self.expect(self.manual(1, 'bench', 3), 'swap', 3)
        self.flow.result(first, 'unknown', 1)
        self.assertIn('未确认', self.flow.view(1)['notice'])
        self.assertEqual(self.tick(1.1, bench=[2]), [])
        self.assertEqual(self.tick(1.49, bench=[2, 3]), [])
        retry = self.expect(self.tick(1.5), 'swap', 3)
        self.flow.result(retry, 'unknown', 1.5)
        self.assertEqual(self.tick(1.6, current=3, bench=[2]), [])
        self.settings['auto_pick_champion'] = True
        self.assertEqual(self.tick(2), [])
        self.assertEqual(self.flow.view(2)['preinput'], 3)
        self.assertEqual(self.manual(3, 'bench', 3), [])
        self.expect(self.tick(3), 'swap', 2)

    def test_select_different_target_during_unverified_cooldown(self):
        self.tick(0, 'ChampSelect', locked=True, current=1, bench=[2, 3])
        self.flow.result(self.expect(self.manual(1, 'bench', 3), 'swap', 3), 'unknown', 1)
        change = self.expect(self.manual(1.1, 'bench', 2), 'swap', 2)
        self.flow.result(change, 'ok', 1.1)
        self.assertEqual(self.tick(2), [])
        self.assertEqual(self.flow.view(2)['preinput'], 2)
        self.settings['auto_preinput_champion'] = False
        self.assertEqual(self.tick(3), [])
        self.assertEqual(self.flow.view(3)['preinput'], 0)
        self.expect(self.manual(4, 'bench', 3), 'swap', 3)
        self.assertEqual(self.flow.view(4)['preinput'], 0)

    def test_stale_swap_cannot_protect_a_new_session(self):
        self.tick(0, 'ChampSelect', locked=True, current=1, bench=[2])
        old = self.expect(self.manual(1, 'bench', 2), 'swap', 2)
        self.settings['preferred_champions'] = [2]
        new = self.expect(self.tick(2, session_id='B'), 'swap', 2)
        self.assertEqual(self.flow.view(2)['preinput'], 0)
        self.flow.result(old, 'ok', 2)
        self.flow.result(new, 'failed', 2)
        self.expect(self.tick(3), 'swap', 2)

    def test_honor_cannot_block_return_even_with_no_receipt(self):
        self.expect(self.tick(0, 'WaitingForStats'), 'honor')
        back = self.expect(self.tick(2, 'PreEndOfGame'), 'return')
        self.flow.result(back, 'failed', 2)
        self.assertEqual(self.tick(3, 'EndOfGame'), [])
        retry = self.expect(self.tick(4), 'return')
        self.flow.result(retry, 'ok', 4)
        self.assertEqual(self.tick(8), [])

    def test_skipped_honor_retried_next_phase_only(self):
        self.settings['auto_play_again_delay'] = 0
        actions = self.tick(0, 'WaitingForStats')
        self.assertEqual([a['kind'] for a in actions], ['honor', 'return'])
        self.flow.result(actions[0], 'skip', 0)
        self.flow.result(actions[1], 'ok', 0)
        self.assertEqual(self.tick(1), [])
        honor = self.expect(self.tick(2, 'PreEndOfGame'), 'honor')
        self.flow.result(honor, 'ok', 2)
        self.assertEqual(self.tick(3, 'EndOfGame'), [])
        self.assertEqual(len(self.tick(4, session_id='B')), 2)

    def test_early_lobby_cancels_return_and_restarts_queue_timer(self):
        self.settings.update(auto_honor=False)
        self.assertEqual(self.tick(0, 'EndOfGame'), [])
        self.assertEqual(self.tick(1, 'Lobby'), [])
        self.assertEqual(self.tick(2), [])
        self.expect(self.tick(3), 'queue')

    def test_disconnect_stop_and_restart_discard_pending_actions(self):
        self.settings['auto_queue_delay'] = 'bad'
        self.assertEqual(self.tick(0), [])
        self.assertEqual(self.tick(2, connected=False), [])
        self.assertFalse(self.flow.view(2)['countdown'])
        self.assertEqual(self.tick(3, connected=True), [])
        old = self.expect(self.tick(5), 'queue')
        self.assertEqual(self.flow.stop(), [])
        self.flow.start()
        self.tick(6)
        current = self.expect(self.tick(8), 'queue')
        self.assertNotEqual(old['id'], current['id'])
        self.flow.result(old, 'ok', 8)
        self.assertEqual(self.flow.stop(), [])

    def test_reconnect_does_not_repeat_success_in_same_verified_session(self):
        self.settings['auto_play_again_delay'] = 0
        first = self.tick(0, 'WaitingForStats')
        self.assertEqual([a['kind'] for a in first], ['honor', 'return'])
        for action in first:
            self.flow.result(action, 'ok', 0)
        self.assertEqual(self.tick(1, connected=False), [])
        self.assertEqual(self.tick(2, 'EndOfGame', connected=True), [])
        self.assertEqual(len(self.tick(3, session_id='different')), 2)

    def test_bounce_after_native_refusal_does_not_resume_online_search(self):
        self.settings['auto_accept_delay'] = 0
        auto = self.expect(self.tick(0, 'ReadyCheck'), 'accept')
        self.assertEqual(self.tick(1, ready_response='Declined'), [])
        self.flow.result(auto, 'ok', 2)
        self.assertIn('暂停', self.flow.view(2)['notice'])
        self.tick(3, 'Matchmaking')
        self.assertEqual(self.tick(4, 'ReadyCheck', ready_response='None'), [])
        self.assertTrue(self.flow.view(4)['paused'])

    def test_disabled_preinput_uses_only_explicit_immediate_swap(self):
        self.settings.update(auto_preinput_champion=False, auto_pick_champion=False)
        self.tick(0, 'ChampSelect', locked=True, current=1, bench=[1, 2])
        self.assertEqual(self.manual(1, 'bench', 1), [])
        self.assertEqual(self.manual(2, 'bench', 7), [])
        action = self.expect(self.manual(3, 'bench', 2), 'swap', 2)
        self.flow.result(action, 'ok', 3)
        self.settings.update(auto_pick_champion=True, preferred_champions=[1])
        self.assertEqual(self.tick(4, current=2, bench=[1]), [])
        self.assertEqual(self.flow.view(4)['preinput'], 0)

    def test_lost_selection_clears_preinput_and_cooldown(self):
        self.tick(0, 'ChampSelect', current=1, locked=True, bench=[7])
        swap = self.expect(self.manual(1, 'bench', 7), 'swap', 7)
        self.flow.result(swap, 'unknown', 1)
        self.assertEqual(self.tick(1.1, connected=False), [])
        self.assertEqual(self.flow.view(1.1)['preinput'], 0)
        self.settings['preferred_champions'] = [7]
        self.expect(self.tick(1.2, connected=True, session_id='B'), 'swap', 7)

def test_current_delay_can_change_without_resetting_elapsed_time():
    for phase, setting, kind in [('Lobby','auto_queue_delay','queue'),
                                 ('ReadyCheck','auto_accept_delay','accept'),
                                 ('EndOfGame','auto_play_again_delay','return')]:
        flow=Flow()
        flow.start()
        snapshot=dict(connected=True,phase=phase,session_id='test',ready_response='None')
        settings={'auto_honor':False,setting:5}
        assert flow.tick(snapshot,settings,100)==[]
        settings[setting]=12
        assert flow.tick(snapshot,settings,106)==[]
        assert '6 秒' in flow.view(106)['countdown']
        settings[setting]=3
        assert [a['kind'] for a in flow.tick(snapshot,settings,107)]==[kind]
        assert flow.tick(snapshot,settings,120)==[]
