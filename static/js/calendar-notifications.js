(() => {
  const configElement = document.getElementById('calendar-notification-config');
  const statusElement = document.getElementById('calendar-notification-status');
  const permissionButton = document.getElementById('request-calendar-notification');
  if (!configElement || !statusElement || !permissionButton) return;

  const config = JSON.parse(configElement.textContent);
  const permissionRequestKey = 'semester4-calendar-permission-requested';

  function setStatus(message) {
    statusElement.textContent = message;
  }

  function permissionState() {
    if (!('Notification' in window)) return 'unsupported';
    return Notification.permission;
  }

  function updatePermissionControls() {
    const permission = permissionState();
    if (permission === 'unsupported') {
      permissionButton.hidden = true;
      setStatus('This browser does not support desktop notifications.');
    } else if (permission === 'granted') {
      permissionButton.hidden = true;
      setStatus(config.enabled
        ? 'Browser permission is allowed. Reminders run while this page is open.'
        : 'Browser permission is allowed. Enable reminders above to receive them.');
    } else if (permission === 'denied') {
      permissionButton.hidden = true;
      setStatus('Notifications are blocked in browser settings. Change the site permission to allow them.');
    } else if (localStorage.getItem(permissionRequestKey)) {
      permissionButton.hidden = true;
      setStatus('Permission was already requested. Use browser site settings if it was dismissed.');
    } else {
      permissionButton.hidden = false;
      setStatus('Allow browser permission once to receive reminders while this page is open.');
    }
    if (!config.enabled && permission === 'granted') {
      setStatus('Reminders are disabled in Calendar settings.');
    }
  }

  function remainingText(startAt) {
    const minutes = Math.max(0, Math.ceil((startAt.getTime() - Date.now()) / 60000));
    if (minutes === 0) return 'now';
    if (minutes === 1) return 'in 1 minute';
    if (minutes < 60) return `in ${minutes} minutes`;
    const hours = Math.ceil(minutes / 60);
    if (hours === 1) return 'in 1 hour';
    if (hours < 24) return `in ${hours} hours`;
    return 'tomorrow';
  }

  async function checkReminders() {
    if (!config.enabled || permissionState() !== 'granted') return;

    const response = await fetch(config.feed_url, {
      cache: 'no-store',
      headers: {'Accept': 'application/json'},
    });
    if (!response.ok) {
      throw new Error(`Calendar reminder feed returned ${response.status}.`);
    }
    const feed = await response.json();
    if (!feed.enabled) return;

    for (const item of feed.items) {
      const startAt = new Date(item.start_at);
      const reminderAt = new Date(item.reminder_at);
      const now = Date.now();
      if (Number.isNaN(startAt.getTime()) || Number.isNaN(reminderAt.getTime())) {
        throw new Error('Calendar reminder feed returned an invalid timestamp.');
      }
      if (reminderAt.getTime() > now || startAt.getTime() < now - 60000) continue;

      const notificationKey = `semester4-reminder:${item.key}:${item.start_at}:${feed.reminder_minutes}`;
      if (localStorage.getItem(notificationKey)) continue;
      const when = remainingText(startAt);
      let body;
      if (item.kind === 'assignment') {
        body = `Assignment deadline ${when}: ${item.title}`;
      } else if (item.kind === 'project') {
        body = `Project milestone ${when}: ${item.title}`;
      } else {
        body = `${item.kind_label} starts ${when}: ${item.title}`;
      }

      const notification = new Notification('Calendar reminder', {
        body,
        tag: notificationKey,
        renotify: false,
      });
      notification.onclick = () => {
        window.focus();
        window.location.assign(item.url);
      };
      localStorage.setItem(notificationKey, 'shown');
    }
  }

  permissionButton.addEventListener('click', async () => {
    if (permissionState() !== 'default') {
      updatePermissionControls();
      return;
    }
    permissionButton.disabled = true;
    localStorage.setItem(permissionRequestKey, '1');
    try {
      await Notification.requestPermission();
      updatePermissionControls();
      await checkReminders();
    } catch (error) {
      console.error('Unable to request browser notification permission.', error);
      setStatus('The browser could not request notification permission.');
    } finally {
      permissionButton.disabled = false;
    }
  });

  updatePermissionControls();
  if (config.enabled && permissionState() === 'granted') {
    checkReminders().catch((error) => {
      console.error('Unable to check Calendar reminders.', error);
      setStatus('Calendar reminders could not be checked. Reload the page to try again.');
    });
    window.setInterval(() => {
      checkReminders().catch((error) => {
        console.error('Unable to check Calendar reminders.', error);
        setStatus('Calendar reminders could not be checked. Reload the page to try again.');
      });
    }, 30000);
  }
})();
