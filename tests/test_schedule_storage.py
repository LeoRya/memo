import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication, QHeaderView, QPushButton

from memo_app import MemoApp, task_deadline


class ScheduleStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        data_paths = patch.object(MemoApp, 'get_data_path',
                                  lambda _, name: str(self.directory / name))
        data_paths.start()
        self.addCleanup(data_paths.stop)
        auto_start = patch.object(MemoApp, 'apply_auto_start')
        auto_start.start()
        self.addCleanup(auto_start.stop)
        (self.directory / 'settings.json').write_text('{"priority_count": 5}')
        self.rule = dict(id='daily', text='复盘', priority=2, frequency='daily',
                         time='08:00', mode='countdown', seconds=1200)

    def window(self):
        window = MemoApp()
        self.addCleanup(window.deleteLater)
        self.addCleanup(lambda: [r.close() for r in window.reminders.values()])
        return window

    def test_startup_catches_up_once_and_keeps_legacy_tasks(self):
        legacy = dict(id=1, text='旧任务', priority=1, created_at='2026-01-01T12:00:00',
                      deadline=60, mode='countdown', status='completed')
        data_file = self.directory / 'tasks.json'
        data_file.write_text(json.dumps([legacy]), encoding='utf-8')
        first = self.window()
        self.assertTrue(first.put_schedule(self.rule))
        saved = json.loads(data_file.read_text(encoding='utf-8'))
        saved['schedules'][0]['next_run'] = '2020-01-01T08:00:00'
        data_file.write_text(json.dumps(saved), encoding='utf-8')

        reopened = self.window()
        self.assertEqual(len(reopened.tasks), 2)
        self.assertEqual(reopened.tasks[0]['id'], 1)
        task = reopened.tasks[1]
        self.assertEqual(task['created_at'].hour, 8)
        self.assertLessEqual(task['created_at'], datetime.now())
        self.assertLess(datetime.now() - task['created_at'], timedelta(days=1))
        self.assertEqual(reopened.reminders[task['id']].deadline, task_deadline(task))
        reopened.complete_task(task['id'])
        reopened.delete_task(task['id'])

        again = self.window()
        self.assertEqual(len(again.tasks), 1)
        next_run = datetime.fromisoformat(again.schedules[0]['next_run'])
        again.start_due_schedules(next_run)
        again.start_due_schedules(next_run)
        self.assertEqual(len(again.tasks), 2)
        self.assertTrue(again.remove_schedule('daily'))
        again.start_due_schedules(next_run + timedelta(days=1))
        self.assertEqual(len(again.tasks), 2)
        self.assertFalse(again.schedules)

    def test_failed_save_retries_without_advancing_or_duplicating(self):
        window = self.window()
        self.assertTrue(window.put_schedule(self.rule))
        next_run = datetime.fromisoformat(window.schedules[0]['next_run'])
        path = self.directory / 'tasks.json'
        before = path.read_bytes()
        with patch('memo_app.os.replace', side_effect=PermissionError('busy')):
            window.start_due_schedules(next_run)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(window.tasks)
        self.assertFalse(window.reminders)
        window.start_due_schedules(next_run)
        window.start_due_schedules(next_run)
        self.assertEqual(len(window.reminders), 1)
        self.assertEqual(len(window.tasks), 1)

    def test_main_panel_tracks_edits_categories_and_removal(self):
        window = self.window()
        table = window.schedule_table
        self.assertTrue(window.schedule_panel.isHidden())
        self.assertTrue(window.put_schedule(self.rule))
        self.assertFalse(window.schedule_panel.isHidden())
        self.assertEqual(table.rowCount(), 1)
        self.assertEqual([table.horizontalHeaderItem(i).text() for i in range(table.columnCount())],
                         ['任务内容', '优先级', '开启周期', '截止时间', '下次开启', '操作'])
        self.assertEqual(table.item(0, 0).text(), '复盘')
        self.assertIn('每天', table.item(0, 2).text())
        self.assertEqual(table.item(0, 3).text(), '倒计时 0:20:00')
        self.assertFalse(window.tasks)
        self.assertFalse(window.reminders)

        header = table.horizontalHeader()
        self.assertEqual(header.sectionResizeMode(2), QHeaderView.Interactive)
        header.resizeSection(2, 185)
        updated = dict(self.rule, text='项目周报', priority=3, frequency='weekly', day=4, time='15:30',
                       mode='datetime', deadline_days=2, deadline_time='18:35')
        self.assertTrue(window.put_schedule(updated))
        self.assertEqual(table.rowCount(), 1)
        self.assertEqual(header.sectionSize(2), 185)
        self.assertEqual(table.item(0, 0).text(), '项目周报')
        self.assertIn('3', table.item(0, 1).text())
        self.assertIn('周五', table.item(0, 2).text())
        self.assertIn('15:30', table.item(0, 2).text())
        self.assertEqual(table.item(0, 3).text(), '2 天后 18:35')
        next_run = datetime.fromisoformat(window.schedules[0]['next_run'])
        self.assertEqual(table.item(0, 4).text(), next_run.strftime('%Y-%m-%d %H:%M'))
        for category in (1, 2):
            window.category_list.setCurrentRow(category)
            self.assertTrue(window.schedule_panel.isHidden())
        window.category_list.setCurrentRow(0)
        self.assertFalse(window.schedule_panel.isHidden())
        self.assertTrue(window.remove_schedule(self.rule['id']))
        self.assertEqual(table.rowCount(), 0)
        self.assertTrue(window.schedule_panel.isHidden())

    def test_row_actions_archive_only_the_displayed_occurrence(self):
        window = self.window()
        self.assertTrue(window.put_schedule(self.rule))
        other = dict(self.rule, id='weekly', text='提交周报', frequency='weekly',
                     day=4, mode='datetime', deadline_days=1, deadline_time='18:30')
        self.assertTrue(window.put_schedule(other))
        starts = {r['id']: datetime.fromisoformat(r['next_run']) for r in window.schedules}
        window.task_input.setText(self.rule['text'])
        window.add_task()
        active_task = window.tasks[0].copy()
        table = window.schedule_table

        def click_action(task, label):
            row = next(i for i in range(table.rowCount()) if table.item(i, 0).text() == task)
            buttons = {b.text(): b for b in table.cellWidget(row, 5).findChildren(QPushButton)}
            self.assertEqual(set(buttons), {'完成', '取消'})
            buttons[label].click()

        click_action('复盘', '完成')
        self.assertEqual(len(window.tasks), 2)
        completed = window.tasks[1]
        self.assertEqual((completed['status'], completed['text'], completed['created_at']),
                         ('completed', '复盘', starts['daily']))
        self.assertEqual(task_deadline(completed), starts['daily'] + timedelta(minutes=20))
        self.assertEqual({r['id']: datetime.fromisoformat(r['next_run']) for r in window.schedules},
                         {'daily': starts['daily'] + timedelta(days=1), 'weekly': starts['weekly']})

        click_action('提交周报', '取消')
        self.assertEqual(len(window.tasks), 3)
        cancelled = window.tasks[2]
        self.assertEqual((cancelled['status'], cancelled['text'], cancelled['created_at']),
                         ('cancelled', '提交周报', starts['weekly']))
        self.assertEqual(task_deadline(cancelled),
                         (starts['weekly'] + timedelta(days=1)).replace(hour=18, minute=30))
        self.assertEqual(window.tasks[0], active_task)
        self.assertEqual(set(window.reminders), {active_task['id']})
        self.assertEqual(table.rowCount(), 2)
        self.assertEqual({r['id']: datetime.fromisoformat(r['next_run']) for r in window.schedules},
                         {'daily': starts['daily'] + timedelta(days=1),
                          'weekly': starts['weekly'] + timedelta(weeks=1)})

    def test_three_schedule_rows_and_their_buttons_fit_after_startup_and_refresh(self):
        start = (datetime.now() + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
        rules = [dict(self.rule, id=str(i), text=f'复盘 {i}', next_run=start.isoformat())
                 for i in range(4)]
        (self.directory / 'tasks.json').write_text(
            json.dumps({'tasks': [], 'schedules': rules}), encoding='utf-8')
        window = self.window()
        window.show()
        table = window.schedule_table
        minimum_height = window.task_table.verticalHeader().defaultSectionSize()

        def check_visible_rows():
            self.app.processEvents()
            self.assertLessEqual(table.rowViewportPosition(2) + table.rowHeight(2),
                                 table.viewport().height())
            for row in range(3):
                self.assertGreaterEqual(table.rowHeight(row), minimum_height)
                cell = table.cellWidget(row, 5)
                buttons = cell.findChildren(QPushButton)
                self.assertEqual({button.text() for button in buttons}, {'完成', '取消'})
                for button in buttons:
                    bounds = button.geometry()
                    self.assertTrue(cell.rect().contains(bounds))
                    self.assertGreater(bounds.top(), 0)
                    self.assertLess(bounds.bottom(), cell.rect().bottom())

        check_visible_rows()
        # 用户拉宽列后出现水平滚动条，刷新数据仍须给三行留足高度。
        table.setColumnWidth(0, table.width())
        self.assertTrue(window.put_schedule(dict(rules[0], text='已修改')))
        check_visible_rows()
        self.assertTrue(table.horizontalScrollBar().isVisible())

    def test_finishing_occurrence_retries_atomically_and_ignores_stale_click_after_restart(self):
        window = self.window()
        self.assertTrue(window.put_schedule(self.rule))
        expected_run = window.schedules[0]['next_run']
        path = self.directory / 'tasks.json'
        original = path.read_bytes()
        with patch('memo_app.os.replace', side_effect=PermissionError('busy')):
            window.finish_schedule_occurrence('daily', expected_run, 'completed')
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(window.schedules[0]['next_run'], expected_run)
        self.assertFalse(window.tasks)
        self.assertFalse(window.reminders)

        window.finish_schedule_occurrence('daily', expected_run, 'completed')
        self.assertTrue(window.put_schedule(dict(self.rule, text='下次复盘')))
        reopened = self.window()
        reopened.finish_schedule_occurrence('daily', expected_run, 'cancelled')
        start = datetime.fromisoformat(expected_run)
        reopened.start_due_schedules(start)
        self.assertEqual(len(reopened.tasks), 1)
        self.assertEqual(reopened.tasks[0]['status'], 'completed')
        self.assertEqual(reopened.tasks[0]['text'], '复盘')
        self.assertEqual(reopened.tasks[0]['created_at'], start)
        self.assertFalse(reopened.reminders)
        self.assertEqual(reopened.schedules[0]['text'], '下次复盘')
        self.assertEqual(datetime.fromisoformat(reopened.schedules[0]['next_run']),
                         start + timedelta(days=1))

    def test_main_panel_restores_future_schedule_and_advances_on_activation(self):
        data_file = self.directory / 'tasks.json'
        next_run = (datetime.now() + timedelta(days=2)).replace(hour=8, minute=0, second=0, microsecond=0)
        saved_rule = dict(self.rule, next_run=next_run.isoformat())
        data_file.write_text(json.dumps({'tasks': [], 'schedules': [saved_rule]}), encoding='utf-8')
        window = self.window()
        table = window.schedule_table
        self.assertFalse(window.schedule_panel.isHidden())
        self.assertEqual(table.rowCount(), 1)
        self.assertEqual(table.item(0, 4).text(), next_run.strftime('%Y-%m-%d %H:%M'))
        self.assertEqual(window.task_table.rowCount(), 0)
        window.start_due_schedules(next_run)
        self.assertEqual(window.task_table.rowCount(), 1)
        self.assertEqual(window.task_table.item(0, 0).text(), self.rule['text'])
        self.assertEqual(len(window.reminders), 1)
        self.assertEqual(table.rowCount(), 1)
        following = next_run + timedelta(days=1)
        self.assertEqual(table.item(0, 4).text(), following.strftime('%Y-%m-%d %H:%M'))
