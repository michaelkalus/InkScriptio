function automationEditor() {
    const data = JSON.parse(document.getElementById('automation-editor-data').textContent);
    let nextUid = 0;
    const withUid = function (step) { return Object.assign({ uid: nextUid++ }, step); };
    return {
        data: data,
        trigger: data.trigger_type,
        steps: data.steps.map(withUid),
        maxSteps: data.max_steps,
        cloudLocked: data.cloud_locked,
        emailLocked: data.email_locked,
        notificationLocked: data.notification_locked,
        webhookLocked: data.webhook_locked,
        actionLabel(step) {
            return data.action_labels[step.action_type] || data.choose_action;
        },
        add() {
            if (this.steps.length >= this.maxSteps) { return; }
            this.steps.push(withUid({
                action_type: '', summary_template: '', mode: 'auto', webhook_endpoint: '',
                initial_action: '', initial_mode: '', error: ''
            }));
        },
        remove(index) {
            if (this.steps.length > 1) { this.steps.splice(index, 1); }
        }
    };
}
