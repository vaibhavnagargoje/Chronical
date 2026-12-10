from django.test import SimpleTestCase

from charthandler.models import ChartTemplate
from charthandler.services import stats


def template(column, label='', unit='', chart_type='line', options=None):
    """An unsaved ChartTemplate with one series: no database needed."""
    chart_options = dict(options or {})
    if unit:
        chart_options['scales'] = {'y': {'title': {'text': unit}}}
    return ChartTemplate(
        title='Test chart',
        chart_type=chart_type,
        chart_options=chart_options,
        y_columns=[column],
        dataset_config=[{'label': label}] if label else [],
    )


class IsAdditiveTests(SimpleTestCase):
    """Counts and amounts may be summed over a breakdown; percentages, rates and averages may not."""

    def test_counts_and_amounts_are_additive(self):
        cases = [
            ('upper_primary_school_i_viii', 'Upper Primary School (I-VIII)', 'No. of Schools'),
            ('upper_primary_school_vi_viii', 'Upper Primary School (VI-VIII)', 'No. of Students'),
            ('administration_others', 'Administration (Others)', 'Amount (Rs.)'),
            ('general_administration', 'General Administration', 'Amount (Rs.)'),
            ('self_generated', 'Self-Generated', 'Amount (Rs.)'),
            ('stamp_and_registration_fee', 'Stamp & Registration Fees', 'Amount (Rs.)'),
            ('hysterectomies_performed', 'Hysterectomies Performed', 'Number'),
            ('major_operations', 'Major Operations', 'Number'),
            ('moderately_anaemic_women', 'Moderately Anaemic Women', 'Number'),
            ('irrigated_area', 'Irrigated Area', 'Area (in Hectares)'),
            ('police_stations', 'Police Stations', 'No. of Registrations'),
        ]
        for column, label, unit in cases:
            with self.subTest(column=column):
                self.assertTrue(stats.is_additive(template(column, label, unit), column))

    def test_rates_shares_and_averages_are_not_additive(self):
        cases = [
            ('turnout_rate', 'Turnout Rate', 'Turnout Rate'),
            ('sex_ratio', 'Sex Ratio (females per 1000 males)', 'No. of Females (per thousand males)'),
            ('vote_share', 'Vote Share', 'Vote Share'),
            ('share_of_cropped_area_irrigated', 'Share of Cropped Area Irrigated', 'Share Irrigated'),
            ('per_capita_district_domestic_product', 'Per Capita NDDP (Rs.)', 'Amount (Rs.)'),
            ('avg_length', 'Average Length of Routes (km)', 'Avg. Route Length (km)'),
            ('avg_milk_per_day', 'Average milk collected per day', 'Amount (in litres)'),
            ('pct_antenatal_care_first_trimester', '% of Antenatal Care Registrations', 'Share of Registrations'),
            ('winning_margin_percentage', 'Winning Margin Percentage', 'Margin (%)'),
            ('still_birth_rate', 'Still Birth Rate', 'Percentage'),
            ('length_of_roads', 'Road Length per 100 sq.km (km)', 'Road Length per 100 sq.km (km)'),
        ]
        for column, label, unit in cases:
            with self.subTest(column=column):
                self.assertFalse(stats.is_additive(template(column, label, unit), column))

    def test_unit_alone_marks_a_series_non_additive(self):
        for unit in ('Share (%)', 'Rate', 'Percentage', 'Per Capita GDDP (Rs.)'):
            with self.subTest(unit=unit):
                self.assertFalse(stats.is_additive(template('value', 'Value', unit), 'value'))

    def test_percentage_charts_are_never_additive(self):
        stacked = template('pedestrians', 'Pedestrians', 'No. of Fatalities', chart_type='percentStackedBar')
        self.assertFalse(stats.is_additive(stacked, 'pedestrians'))
        flagged = template('pedestrians', 'Pedestrians', 'No. of Fatalities', options={'is_percentage_format': True})
        self.assertFalse(stats.is_additive(flagged, 'pedestrians'))
