import React, { useEffect, useRef, useState } from 'react';
import {
  DashboardReportingPeriod,
  DashboardSummary,
  SecureAPI,
} from '../lib/secureApi';

interface RevenueSummaryProps {
  propertyId: string;
  period: DashboardReportingPeriod;
  periodLabel: string;
  authScope: string;
}

function formatDecimalCurrency(amount: string): string {
  const [integerPart, decimalPart = ''] = amount.split('.');
  const isNegative = integerPart.startsWith('-');
  const digits = isNegative ? integerPart.slice(1) : integerPart;
  const groupedInteger = digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const cents = decimalPart.padEnd(2, '0').slice(0, 2);

  return `${isNegative ? '-' : ''}${groupedInteger}.${cents}`;
}

export const RevenueSummary: React.FC<RevenueSummaryProps> = ({
  propertyId,
  period,
  periodLabel,
  authScope,
}) => {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const requestId = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    const currentRequestId = ++requestId.current;

    setData(null);
    setError('');
    setLoading(true);

    const fetchRevenue = async () => {
      try {
        const response = await SecureAPI.getDashboardSummary(
          propertyId,
          period,
          controller.signal,
        );

        if (!controller.signal.aborted && currentRequestId === requestId.current) {
          setData(response);
        }
      } catch (requestError) {
        if (!controller.signal.aborted && currentRequestId === requestId.current) {
          console.error(requestError);
          setError('Revenue data could not be loaded. Please try again.');
        }
      } finally {
        if (!controller.signal.aborted && currentRequestId === requestId.current) {
          setLoading(false);
        }
      }
    };

    void fetchRevenue();
    return () => controller.abort();
  }, [authScope, period.month, period.year, propertyId]);

  if (loading) {
    return (
      <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-200" aria-busy="true">
        <div className="animate-pulse space-y-4">
          <div className="h-4 bg-gray-100 rounded w-1/3" />
          <div className="h-8 bg-gray-100 rounded w-1/2" />
          <div className="flex gap-4 pt-4">
            <div className="h-12 bg-gray-100 rounded flex-1" />
            <div className="h-12 bg-gray-100 rounded flex-1" />
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return <div role="alert" className="p-4 text-red-700 bg-red-50 rounded-lg">{error}</div>;
  }

  if (!data) return null;

  return (
    <div className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden hover:shadow-md transition-shadow duration-300">
      <div className="p-6">
        <div className="mb-6">
          <h2 className="text-sm font-medium text-gray-500 uppercase tracking-wide">
            Total revenue · {periodLabel}
          </h2>
          <div className="flex items-baseline gap-2 mt-1">
            <span className="text-3xl font-bold text-gray-900 tracking-tight tabular-nums">
              {data.currency} {formatDecimalCurrency(data.total_revenue)}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4 pt-4 border-t border-gray-100">
          <div>
            <p className="text-xs text-gray-500 font-medium uppercase tracking-wider">Property ID</p>
            <p className="text-sm font-semibold text-gray-700 font-mono mt-1">{data.property_id}</p>
          </div>
          <div>
            <p className="text-xs text-gray-500 font-medium uppercase tracking-wider">Reservations</p>
            <p className="text-sm font-semibold text-gray-700 mt-1">
              {data.reservations_count} <span className="font-normal text-gray-400">bookings</span>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
