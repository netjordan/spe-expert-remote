/* SPE Remote Control - JavaScript */
/* Originally by OH2GEK, updated by G7SMD */

var ws;
var reconnectAttempts = 0;
var reconnectTimer = null;
var isConnected = false;
var isSerialConnected = false;

// Peak hold and averaging settings
var peakHoldTime = 2000;  // ms to hold peak
var avgSamples = 5;       // samples for moving average

// Power tracking
var powerHistory = [];
var peakPower = 0;
var peakPowerTime = 0;
var maxPower = 1500;  // Will be set from server data

// SWR tracking
var swrHistory = [];
var peakSwr = 0;
var peakSwrTime = 0;

// WebSocket server URL - automatically uses current host
var WS_URL = (window.location.protocol === 'https:' ? 'wss://' : 'ws://') +
             window.location.host + '/ws';

function setStatusDot(id, status) {
    var dot = document.getElementById(id);
    dot.classList.remove('green', 'red', 'yellow');
    dot.classList.add(status);
}

function updateConnectionStatus(status) {
    if (status === 'connected') {
        setStatusDot('ws-dot', 'green');
        isConnected = true;
    } else if (status === 'connecting') {
        setStatusDot('ws-dot', 'yellow');
        isConnected = false;
    } else {
        setStatusDot('ws-dot', 'red');
        isConnected = false;
    }
    updateButtons();
}

function updateSerialStatus(connected) {
    isSerialConnected = connected;
    setStatusDot('serial-dot', connected ? 'green' : 'red');
    updateButtons();
}

function updateButtons() {
    var enabled = isConnected && isSerialConnected;
    ['oper-btn', 'gain-btn', 'ant-btn', 'tune-btn', 'input-btn'].forEach(function(id) {
        document.getElementById(id).disabled = !enabled;
    });
}

function connect() {
    if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
    }

    updateConnectionStatus('connecting');

    try {
        ws = new WebSocket(WS_URL);
    } catch (e) {
        scheduleReconnect();
        return;
    }

    ws.onopen = function() {
        reconnectAttempts = 0;
        updateConnectionStatus('connected');
    };

    ws.onmessage = function(evt) {
        handleMessage(evt.data);
    };

    ws.onclose = function() {
        updateConnectionStatus('disconnected');
        updateSerialStatus(false);
        scheduleReconnect();
    };

    ws.onerror = function() {};
}

function scheduleReconnect() {
    if (reconnectTimer) return;
    var delay = Math.min(1000 * Math.pow(2, reconnectAttempts), 30000);
    reconnectAttempts++;
    reconnectTimer = setTimeout(function() {
        reconnectTimer = null;
        connect();
    }, delay);
}

function sendCommand(cmd) {
    if (ws && ws.readyState === WebSocket.OPEN && isSerialConnected) {
        ws.send(cmd);
    }
}

function getMeterClass(value, goodMax, warnMax) {
    if (value <= goodMax) return 'good';
    if (value <= warnMax) return 'warn';
    return 'bad';
}

function updatePowerBarLabels(max) {
    // Update the power bar scale labels based on max power
    var labels = document.getElementById('power-labels');
    if (labels) {
        var quarter = Math.round(max / 4);
        var half = Math.round(max / 2);
        var threeQuarter = Math.round(max * 3 / 4);
        labels.innerHTML =
            '<span>0</span>' +
            '<span>' + quarter + '</span>' +
            '<span>' + half + '</span>' +
            '<span>' + threeQuarter + '</span>' +
            '<span>' + max + 'W</span>';
    }
}

function updateMovingAverage(history, newValue, maxSamples) {
    history.push(newValue);
    if (history.length > maxSamples) {
        history.shift();
    }
    var sum = history.reduce(function(a, b) { return a + b; }, 0);
    return sum / history.length;
}

function updatePeakHold(currentValue, peak, peakTime, holdTime) {
    var now = Date.now();
    if (currentValue >= peak || now - peakTime > holdTime) {
        return { peak: currentValue, time: now };
    }
    return { peak: peak, time: peakTime };
}

function handleMessage(msg) {
    var data;
    try {
        data = JSON.parse(msg);
    } catch (e) {
        return;
    }

    if (typeof data.serial_connected !== 'undefined') {
        updateSerialStatus(data.serial_connected);
    }

    if (!data.op_status) return;

    // Update timestamp
    var now = new Date();
    document.getElementById('last-update').textContent =
        now.toLocaleTimeString();

    // Power with averaging and peak hold
    var pOutRaw = data.p_out === "0000" ? 0 : parseInt(data.p_out, 10) || 0;

    // If power is 0, clear history for instant response
    if (pOutRaw === 0) {
        powerHistory = [];
    }

    // Update moving average
    var pOutAvg = updateMovingAverage(powerHistory, pOutRaw, avgSamples);

    // Update peak hold
    var peakResult = updatePeakHold(pOutRaw, peakPower, peakPowerTime, peakHoldTime);
    peakPower = peakResult.peak;
    peakPowerTime = peakResult.time;

    // Display averaged value
    var displayPower = Math.round(pOutAvg);
    document.getElementById('power-value').textContent = displayPower || '----';

    // Bar shows current averaged power
    document.getElementById('power-bar').style.width =
        Math.min((displayPower / maxPower) * 100, 100) + '%';

    // Peak marker shows peak position
    document.getElementById('peak-marker').style.left =
        Math.min((peakPower / maxPower) * 100, 100) + '%';

    // Show peak indicator text if peak differs significantly from average
    var peakIndicator = document.getElementById('peak-value');
    if (peakIndicator) {
        if (peakPower > displayPower + 50 && peakPower > 0) {
            peakIndicator.textContent = 'PK:' + Math.round(peakPower);
            peakIndicator.style.display = 'inline';
        } else {
            peakIndicator.style.display = 'none';
        }
    }

    // TX/RX badge
    var txBadge = document.getElementById('tx-badge');
    txBadge.textContent = data.tx_status;
    txBadge.classList.toggle('tx-active', data.tx_status === 'TX');

    // Oper badge
    var operBadge = document.getElementById('oper-badge');
    var operBtn = document.getElementById('oper-btn');
    if (data.op_status === 'Oper') {
        operBadge.textContent = 'OPER';
        operBadge.classList.add('oper-active');
        operBtn.classList.add('active');
    } else {
        operBadge.textContent = 'STBY';
        operBadge.classList.remove('oper-active');
        operBtn.classList.remove('active');
    }

    // Info badges
    document.getElementById('band-badge').textContent = data.band || '--';
    document.getElementById('ant-badge').textContent = 'ANT:' + (data.tx_antenna || '--');
    document.getElementById('input-badge').textContent = 'IN:' + (data.input || '--');

    // Gain button
    var gainText = data.p_level;
    if (gainText === 'H') gainText = 'HIGH';
    else if (gainText === 'M') gainText = 'MID';
    else if (gainText === 'L') gainText = 'LOW';
    document.getElementById('gain-btn').textContent = gainText || 'Gain';

    // SWR with peak hold
    var swrRaw = parseFloat(data.swr) || 0;

    // Reset SWR peak when not transmitting or very low
    if (swrRaw < 0.1 || data.tx_status === 'RX') {
        peakSwr = 0;
        peakSwrTime = 0;
    }

    var swrPeakResult = updatePeakHold(swrRaw, peakSwr, peakSwrTime, peakHoldTime);
    peakSwr = swrPeakResult.peak;
    peakSwrTime = swrPeakResult.time;

    // Show peak SWR when transmitting, otherwise show current
    var swrDisplay = (data.tx_status === 'TX' && peakSwr > 0) ? peakSwr : swrRaw;
    var swrEl = document.getElementById('swr-value');
    swrEl.textContent = swrDisplay.toFixed(1);
    swrEl.className = 'meter-value ' + getMeterClass(swrDisplay, 1.5, 2.5);

    var amp = parseFloat(data.drain) || 0;
    var ampEl = document.getElementById('amp-value');
    ampEl.textContent = amp.toFixed(1);
    ampEl.className = 'meter-value ' + getMeterClass(amp, 20, 28);

    var temp = parseFloat(data.pa_temp) || 0;
    var tempEl = document.getElementById('temp-value');
    tempEl.textContent = temp.toFixed(0) + '°';
    tempEl.className = 'meter-value ' + getMeterClass(temp, 45, 60);

    var volts = parseFloat(data.voltage) || 0;
    var voltsEl = document.getElementById('volts-value');
    voltsEl.textContent = volts.toFixed(0);
    // Voltage: 0V expected in Standby, otherwise depends on power level
    var voltsGood = false;
    if (data.op_status !== 'Oper') {
        // In Standby, 0V is expected
        voltsGood = volts < 5;
    } else if (data.p_level === 'L') {
        voltsGood = volts >= 34 && volts <= 40;
    } else if (data.p_level === 'M') {
        voltsGood = volts >= 41 && volts <= 47;
    } else {
        voltsGood = volts >= 47 && volts <= 53;
    }
    voltsEl.className = 'meter-value ' + (voltsGood ? 'good' : 'bad');

    // ASWR
    document.getElementById('aswr-value').textContent = data.aswr || '--';

    // Model name and max power
    if (data.model) {
        document.getElementById('model-name').textContent = data.model;
        document.title = 'SPE ' + data.model + ' Remote';
    }
    if (data.max_power && data.max_power !== maxPower) {
        maxPower = data.max_power;
        updatePowerBarLabels(maxPower);
    }

    // Alerts
    var alertEl = document.getElementById('alert-display');
    var errorText = (data.error || '').trim();
    var warnText = (data.warnings || '').trim();
    alertEl.textContent = errorText || warnText || '';
    alertEl.classList.remove('has-error', 'has-warning');
    if (errorText) alertEl.classList.add('has-error');
    else if (warnText) alertEl.classList.add('has-warning');
}

// Initialise when DOM is ready
document.addEventListener('DOMContentLoaded', function() {
    // Button handlers
    document.getElementById('oper-btn').onclick = function() { sendCommand('oper'); };
    document.getElementById('gain-btn').onclick = function() { sendCommand('gain'); };
    document.getElementById('ant-btn').onclick = function() { sendCommand('antenna'); };
    document.getElementById('tune-btn').onclick = function() { sendCommand('tune'); };
    document.getElementById('input-btn').onclick = function() { sendCommand('input'); };

    // Start connection
    connect();
});
