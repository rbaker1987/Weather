// Shared Chart.js defaults. Chart.js draws every legend entry as a filled box, even
// for line series; here each entry matches how its series is drawn: a line (dashed
// when the series is dashed) for line series and a filled swatch for bars.
(function () {
  'use strict';

  const Chart = window.Chart;
  if (!Chart) {
    return;
  }

  const labels = Chart.defaults.plugins.legend.labels;
  const defaultGenerateLabels = labels.generateLabels;

  labels.usePointStyle = true;
  labels.pointStyleWidth = 28;
  labels.generateLabels = function (chart) {
    return defaultGenerateLabels.call(this, chart).map((item) => {
      const dataset = chart.data.datasets[item.datasetIndex] || {};
      const type = dataset.type || chart.config.type;
      if (type !== 'line') {
        item.pointStyle = 'rect';
        return item;
      }
      // With point styles on, Chart.js styles the entry from the point marker, so
      // take the dash and width from the line itself.
      item.pointStyle = 'line';
      item.lineDash = dataset.borderDash || [];
      item.lineWidth =
        typeof dataset.borderWidth === 'number' ? dataset.borderWidth : 3;
      return item;
    });
  };
})();
