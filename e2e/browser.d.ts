// Browser APIs exposed on the pages exercised by these tests.
interface E2EChart {
  canvas: HTMLCanvasElement;
  id: string | number;
  data: { labels: string[]; datasets: Array<{ data: number[] }> };
  options: {
    animation: boolean | Record<string, object>;
    onClick?: (event: Event, elements: Array<{ index: number; datasetIndex: number }>) => void;
    scales: { y: { min: number; max: number; ticks: { stepSize: number } } };
  };
}

interface Window {
  Chart: {
    instances: Record<string, E2EChart>;
    getChart(canvas: HTMLCanvasElement): E2EChart | undefined;
  };
  deleteTask(id: string): Promise<void>;
  showConfirm(options: { message: string; onConfirm: () => void }): void;
  showDayTasksModal(year: string, month: string, day: string, label: string): void;
  __E2E_TASK_XSS__?: boolean;
  __E2E_XSS_EXECUTED__?: boolean;
}
