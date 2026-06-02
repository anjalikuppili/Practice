from datetime import date

from django.test import SimpleTestCase

from dashboard_employee.services import generate_attendance_data


class GenerateAttendanceDataTests(SimpleTestCase):
    def build_result(self, record=None, target_date=date(2026, 3, 16)):
        attendance_map = {}
        if record is not None:
            attendance_map[target_date.strftime('%d/%m/%Y')] = record

        return generate_attendance_data(
            user=None,
            attendance_map=attendance_map,
            start_date=target_date,
            end_date=target_date,
            today=date(2026, 3, 31),
            holiday_dates=set(),
            parse_api_datetime=lambda *args, **kwargs: None,
        )[0]

    def test_status_normalization_uses_valid_punch_times(self):
        cases = [
            (
                'worked week off becomes PH',
                {'Status': 'WO', 'INTime': '09:29', 'WorkTime': '08:12'},
                {'date': '16 Mar', 'status': 'PH', 'work_time': '08:12'},
            ),
            (
                'week off without real punch stays WO',
                {'Status': 'WO', 'INTime': '--:--', 'WorkTime': '00:00'},
                {'date': '16 Mar', 'status': 'WO', 'work_time': '00:00'},
            ),
            (
                'worked holiday becomes PH',
                {'Status': 'HL', 'INTime': '09:29', 'WorkTime': '08:12'},
                {'date': '16 Mar', 'status': 'PH', 'work_time': '08:12'},
            ),
            (
                'holiday without real punch stays HL',
                {'Status': 'HL', 'INTime': '--:--', 'WorkTime': None},
                {'date': '16 Mar', 'status': 'HL', 'work_time': None},
            ),
            (
                'present requires valid in time',
                {'Status': 'P', 'INTime': '09:29', 'WorkTime': '08:12'},
                {'date': '16 Mar', 'status': 'P', 'work_time': '08:12'},
            ),
            (
                'present with placeholder punch becomes absent',
                {'Status': 'P', 'INTime': '--:--', 'WorkTime': '08:12'},
                {'date': '16 Mar', 'status': 'A', 'work_time': '08:12'},
            ),
            (
                'half day stays half day',
                {'Status': 'P/2', 'INTime': '--:--', 'WorkTime': '04:05'},
                {'date': '16 Mar', 'status': 'P/2', 'work_time': '04:05'},
            ),
            (
                'absent stays absent',
                {'Status': 'A', 'INTime': '--:--', 'WorkTime': None},
                {'date': '16 Mar', 'status': 'A', 'work_time': None},
            ),
            (
                'unknown status becomes absent',
                {'Status': 'X', 'INTime': '09:29', 'WorkTime': None},
                {'date': '16 Mar', 'status': 'A', 'work_time': None},
            ),
            (
                'zeroed placeholder time becomes absent',
                {'Status': 'P', 'INTime': '00:00', 'WorkTime': None},
                {'date': '16 Mar', 'status': 'A', 'work_time': None},
            ),
        ]

        for label, record, expected in cases:
            with self.subTest(label=label):
                self.assertEqual(self.build_result(record), expected)

    def test_missing_record_defaults_to_absent(self):
        self.assertEqual(
            self.build_result(record=None),
            {'date': '16 Mar', 'status': 'A', 'work_time': None},
        )

    def test_future_dates_stay_unclassified(self):
        target_date = date(2026, 4, 10)
        result = generate_attendance_data(
            user=None,
            attendance_map={},
            start_date=target_date,
            end_date=target_date,
            today=date(2026, 4, 6),
            holiday_dates=set(),
            parse_api_datetime=lambda *args, **kwargs: None,
        )[0]

        self.assertEqual(
            result,
            {'date': '10 Apr', 'status': '', 'work_time': None},
        )
