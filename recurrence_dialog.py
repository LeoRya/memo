from datetime import datetime
from uuid import uuid4

from PyQt5.QtCore import Qt, QTime, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFormLayout, QHeaderView,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QTimeEdit, QVBoxLayout,
    QWidget,
)
from recurrence import occurrence_deadline


WEEKDAYS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')


def frequency_text(rule):
    if rule['frequency'] == 'weekly':
        return '每' + WEEKDAYS[rule['day']]
    if rule['frequency'] == 'monthly':
        return f"每月 {rule['day']} 日"
    return '每天'


def deadline_text(rule):
    if rule['mode'] == 'countdown':
        hours, rest = divmod(rule['seconds'], 3600)
        minutes, seconds = divmod(rest, 60)
        return f'倒计时 {hours}:{minutes:02}:{seconds:02}'
    days = rule['deadline_days']
    day = {0: '当天', 1: '次日'}.get(days, f'{days} 天后')
    return f"{day} {rule['deadline_time']}"


class ScheduleTable(QTableWidget):
    occurrence_action_requested = pyqtSignal(str, str, str)

    def __init__(self, parent=None, *, with_actions=False):
        labels = ['任务内容', '优先级', '开启周期']
        labels += ['截止时间', '下次开启', '操作'] if with_actions else ['下次开启']
        super().__init__(0, len(labels), parent)
        self.with_actions = with_actions
        self.setHorizontalHeaderLabels(labels)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().hide()
        header = self.horizontalHeader()
        if with_actions:
            header.setSectionResizeMode(QHeaderView.Interactive)
            self.setWordWrap(False)
            for column, width in enumerate((149, 62, 106, 120, 153, 174)):
                self.setColumnWidth(column, width)
        else:
            header.setSectionResizeMode(QHeaderView.ResizeToContents)
            header.setSectionResizeMode(0, QHeaderView.Stretch)

    def row_actions(self, rule_id, next_run):
        actions = QWidget()
        actions.setObjectName('taskActions')
        layout = QHBoxLayout(actions)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        for text, status in [('完成', 'completed'), ('取消', 'cancelled')]:
            button = QPushButton(text)
            button.setFixedSize(80, 32)
            button.setToolTip(f'{text}本次任务，后续仍按周期开启')
            button.clicked.connect(
                lambda checked, action=status: self.occurrence_action_requested.emit(rule_id, next_run, action)
            )
            layout.addWidget(button)
        return actions

    def selected_id(self):
        rows = self.selectionModel().selectedRows()
        if rows:
            return self.item(rows[0].row(), 0).data(Qt.UserRole)

    def set_schedules(self, schedules, selected_id=None):
        if selected_id is None:
            selected_id = self.selected_id()
        self.clearSelection()
        self.setRowCount(len(schedules))
        for row, rule in enumerate(sorted(schedules, key=lambda rule: rule['next_run'])):
            task = QTableWidgetItem(rule['text'])
            task.setData(Qt.UserRole, rule['id'])
            task.setToolTip(rule['text'])
            self.setItem(row, 0, task)
            self.setItem(row, 1, QTableWidgetItem(str(rule['priority'])))
            self.setItem(row, 2, QTableWidgetItem(f"{frequency_text(rule)} {rule['time']}"))
            start = datetime.fromisoformat(rule['next_run'])
            next_item = QTableWidgetItem(start.strftime('%Y-%m-%d %H:%M'))
            next_item.setToolTip(next_item.text())
            if self.with_actions:
                deadline = QTableWidgetItem(deadline_text(rule))
                deadline.setToolTip(occurrence_deadline(rule, start).strftime('%Y-%m-%d %H:%M:%S'))
                self.setItem(row, 3, deadline)
                self.setItem(row, 4, next_item)
                self.setCellWidget(row, 5, self.row_actions(rule['id'], rule['next_run']))
            else:
                self.setItem(row, 3, next_item)
            if selected_id == rule['id']:
                self.selectRow(row)
        self.resizeRowsToContents()


class ScheduleDialog(QDialog):
    def __init__(self, parent, selected_id=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle('周期任务')
        self.resize(700, 370)
        layout = QVBoxLayout(self)

        self.table = ScheduleTable()
        layout.addWidget(self.table)

        hint = QLabel('当月没有指定日期时跳过该月。应用关闭期间错过多次开启时，重新打开后，每个周期任务只补开最近一次。')
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        create = QPushButton('新建任务')
        self.edit = QPushButton('编辑任务')
        self.remove = QPushButton('删除任务')
        close = QPushButton('关闭')
        buttons.addWidget(create)
        buttons.addWidget(self.edit)
        buttons.addWidget(self.remove)
        buttons.addStretch()
        buttons.addWidget(close)
        layout.addLayout(buttons)

        create.clicked.connect(lambda: self.open_editor())
        self.edit.clicked.connect(self.edit_selected)
        self.remove.clicked.connect(self.remove_selected)
        close.clicked.connect(self.accept)
        self.table.itemDoubleClicked.connect(self.edit_selected)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        parent.schedules_changed.connect(self.refresh)
        self.refresh(selected_id)

    def refresh(self, selected_id=None):
        self.table.set_schedules(self.parent().schedules, selected_id)
        self.update_buttons()

    def update_buttons(self):
        selected = bool(self.table.selectionModel().selectedRows())
        self.edit.setEnabled(selected)
        self.remove.setEnabled(selected)

    def open_editor(self, rule=None):
        RuleEditor(self, self.parent(), rule).exec_()

    def edit_selected(self):
        rule_id = self.table.selected_id()
        for rule in self.parent().schedules:
            if rule['id'] == rule_id:
                self.open_editor(rule)
                return

    def remove_selected(self):
        remove_schedule_with_confirmation(self, self.parent(), self.table.selected_id())


def remove_schedule_with_confirmation(parent, app_window, rule_id):
    if rule_id is None:
        return False
    answer = QMessageBox.question(parent, '删除任务', '确定删除这个周期任务并停止后续开启？已经生成的任务可以继续处理。',
                                  QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
    if answer != QMessageBox.Yes:
        return False
    if app_window.remove_schedule(rule_id):
        return True
    QMessageBox.warning(parent, '删除失败', '无法保存更改，请检查任务文件是否可写。')
    return False


class RuleEditor(QDialog):
    def __init__(self, parent, app_window, rule=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle('编辑任务' if rule else '新建任务')
        self.setMinimumWidth(380)
        self.app_window = app_window
        rule = rule or {}
        self.rule_id = rule.get('id') or uuid4().hex
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.task = QLineEdit(rule.get('text', ''))
        form.addRow('任务内容', self.task)
        self.priority = QComboBox()
        count = self.app_window.settings['priority_count']
        for value in range(1, count + 1):
            self.priority.addItem(str(value), value)
        priority = rule.get('priority', 1)
        if priority > count:
            self.priority.addItem(f'{priority}（原优先级）', priority)
        self.priority.setCurrentIndex(self.priority.findData(priority))
        form.addRow('优先级', self.priority)

        self.frequency = QComboBox()
        for title, value in [('每天', 'daily'), ('每周', 'weekly'), ('每月', 'monthly')]:
            self.frequency.addItem(title, value)
        self.weekday = QComboBox()
        self.weekday.addItems(WEEKDAYS)
        self.month_day = QSpinBox()
        self.month_day.setRange(1, 31)
        self.month_day.setSuffix(' 日')
        self.day_options = QStackedWidget()
        self.day_options.addWidget(QWidget())
        self.day_options.addWidget(self.weekday)
        self.day_options.addWidget(self.month_day)
        frequency_row = QHBoxLayout()
        frequency_row.addWidget(self.frequency)
        frequency_row.addWidget(self.day_options)
        form.addRow('开启周期', frequency_row)
        self.frequency.currentIndexChanged.connect(self.day_options.setCurrentIndex)
        frequency = rule.get('frequency', 'daily')
        self.frequency.setCurrentIndex(self.frequency.findData(frequency))
        if frequency == 'weekly':
            self.weekday.setCurrentIndex(rule['day'])
        elif frequency == 'monthly':
            self.month_day.setValue(rule['day'])

        self.start_time = QTimeEdit(QTime.fromString(rule.get('time', '09:00'), 'HH:mm'))
        self.start_time.setDisplayFormat('HH:mm')
        form.addRow('开启时间', self.start_time)
        self.mode = QComboBox()
        self.mode.addItem('具体时间', 'datetime')
        self.mode.addItem('倒计时（秒）', 'countdown')
        form.addRow('截止方式', self.mode)

        deadline = QWidget()
        deadline_row = QHBoxLayout(deadline)
        deadline_row.setContentsMargins(0, 0, 0, 0)
        self.deadline_days = QSpinBox()
        self.deadline_days.setRange(0, 365)
        self.deadline_days.setSuffix(' 天后')
        self.deadline_days.setSpecialValueText('开启当天')
        self.deadline_days.setValue(rule.get('deadline_days', 0))
        self.deadline_time = QTimeEdit(QTime.fromString(rule.get('deadline_time', '17:00'), 'HH:mm'))
        self.deadline_time.setDisplayFormat('HH:mm')
        deadline_row.addWidget(self.deadline_days)
        deadline_row.addWidget(self.deadline_time)
        self.seconds = QSpinBox()
        self.seconds.setRange(1, 86400)
        self.seconds.setSuffix(' 秒')
        self.seconds.setValue(rule.get('seconds', 3600))
        self.deadline_options = QStackedWidget()
        self.deadline_options.addWidget(deadline)
        self.deadline_options.addWidget(self.seconds)
        form.addRow('截止设置', self.deadline_options)
        self.mode.currentIndexChanged.connect(self.deadline_options.setCurrentIndex)
        self.mode.setCurrentIndex(self.mode.findData(rule.get('mode', 'datetime')))

        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        layout.addWidget(self.feedback)
        buttons = QHBoxLayout()
        buttons.addStretch()
        save = QPushButton('保存')
        save.setDefault(True)
        cancel = QPushButton('取消')
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)
        save.clicked.connect(self.save)
        cancel.clicked.connect(self.reject)

    def save(self):
        text = self.task.text().strip()
        mode = self.mode.currentData()
        if not text:
            self.feedback.setText('请输入任务内容。')
            self.feedback.show()
            self.task.setFocus()
            return
        if (mode == 'datetime' and self.deadline_days.value() == 0
                and self.deadline_time.time() <= self.start_time.time()):
            self.feedback.setText('当天的截止时间须晚于开启时间。跨天截止时，请调整天数。')
            self.feedback.show()
            self.deadline_time.setFocus()
            return
        frequency = self.frequency.currentData()
        day = {'daily': 0, 'weekly': self.weekday.currentIndex(), 'monthly': self.month_day.value()}[frequency]
        rule = {
            'id': self.rule_id, 'text': text, 'priority': self.priority.currentData(),
            'frequency': frequency, 'day': day, 'time': self.start_time.time().toString('HH:mm'),
            'mode': mode, 'deadline_days': self.deadline_days.value(),
            'deadline_time': self.deadline_time.time().toString('HH:mm'), 'seconds': self.seconds.value(),
        }
        if self.app_window.put_schedule(rule):
            self.accept()
        else:
            self.feedback.setText('保存失败，请检查任务文件是否可写后重试。')
            self.feedback.show()
