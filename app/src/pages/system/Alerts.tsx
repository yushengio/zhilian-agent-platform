import AlertsView from './AlertsView';
import useAlerts from './useAlerts';
export default function SystemAlerts() {
  const vm = useAlerts();
  return <AlertsView vm={vm} />;
}
