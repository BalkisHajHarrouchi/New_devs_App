import React, { useEffect, useMemo, useState } from 'react';
import { RevenueSummary } from './RevenueSummary';
import { DashboardProperty, SecureAPI } from '../lib/secureApi';
import { useAuth } from '../contexts/AuthContext.new';

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

const Dashboard: React.FC = () => {
  const { user } = useAuth();
  const [properties, setProperties] = useState<DashboardProperty[]>([]);
  const [selectedProperty, setSelectedProperty] = useState('');
  const [propertiesLoading, setPropertiesLoading] = useState(true);
  const [propertiesError, setPropertiesError] = useState('');
  const [refreshAttempt, setRefreshAttempt] = useState(0);
  const [isMonthly, setIsMonthly] = useState(true);
  const [month, setMonth] = useState(3);
  const [year, setYear] = useState(2024);

  const authScope = `${user?.id ?? 'anonymous'}:${user?.tenant_id ?? 'unknown'}`;
  const period = useMemo(
    () => (isMonthly ? { month, year } : {}),
    [isMonthly, month, year],
  );
  const periodLabel = isMonthly ? `${MONTHS[month - 1]} ${year}` : 'All time';

  useEffect(() => {
    let cancelled = false;

    setProperties([]);
    setSelectedProperty('');
    setPropertiesError('');

    if (!user) {
      setPropertiesLoading(false);
      return () => {
        cancelled = true;
      };
    }

    setPropertiesLoading(true);
    const loadProperties = async () => {
      try {
        const response = await SecureAPI.getDashboardProperties();
        if (cancelled) return;

        const tenantProperties = response.items || [];
        setProperties(tenantProperties);
        setSelectedProperty(tenantProperties[0]?.id || '');
      } catch (loadError) {
        if (cancelled) return;
        console.error(loadError);
        setPropertiesError('Properties could not be loaded. Please try again.');
      } finally {
        if (!cancelled) setPropertiesLoading(false);
      }
    };

    void loadProperties();
    return () => {
      cancelled = true;
    };
  }, [authScope, refreshAttempt, user]);

  return (
    <div className="p-4 lg:p-6 min-h-full">
      <div className="max-w-7xl mx-auto">
        <h1 className="text-2xl font-bold mb-6 text-gray-900">Property Management Dashboard</h1>

        <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-4 lg:p-6">
          <div className="mb-6">
            <div className="flex flex-col lg:flex-row lg:justify-between lg:items-start gap-4">
              <div>
                <h2 className="text-lg lg:text-xl font-medium text-gray-900 mb-2">Revenue Overview</h2>
                <p className="text-sm lg:text-base text-gray-600">
                  Revenue performance for {periodLabel}
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 lg:items-end">
                <label className="flex flex-col text-xs font-medium text-gray-700 gap-1">
                  Property
                  <select
                    value={selectedProperty}
                    onChange={(event) => setSelectedProperty(event.target.value)}
                    disabled={propertiesLoading || !properties.length}
                    className="block min-w-[200px] px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-sm disabled:bg-gray-100 disabled:text-gray-500"
                  >
                    <option value="">
                      {propertiesLoading ? 'Loading properties…' : 'Select a property'}
                    </option>
                    {properties.map((property) => (
                      <option key={property.id} value={property.id}>{property.name}</option>
                    ))}
                  </select>
                </label>

                <label className="flex flex-col text-xs font-medium text-gray-700 gap-1">
                  Reporting period
                  <select
                    value={isMonthly ? 'monthly' : 'all'}
                    onChange={(event) => setIsMonthly(event.target.value === 'monthly')}
                    className="px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-sm"
                  >
                    <option value="monthly">Monthly</option>
                    <option value="all">All time</option>
                  </select>
                </label>

                <label className="flex flex-col text-xs font-medium text-gray-700 gap-1">
                  Month
                  <select
                    value={month}
                    onChange={(event) => setMonth(Number(event.target.value))}
                    disabled={!isMonthly}
                    className="px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-sm disabled:bg-gray-100 disabled:text-gray-500"
                  >
                    {MONTHS.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}
                  </select>
                </label>

                <label className="flex flex-col text-xs font-medium text-gray-700 gap-1">
                  Year
                  <input
                    type="number"
                    min="1"
                    max="9998"
                    value={year}
                    onChange={(event) => setYear(Number(event.target.value))}
                    disabled={!isMonthly}
                    className="px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500 text-sm disabled:bg-gray-100 disabled:text-gray-500"
                  />
                </label>
              </div>
            </div>
          </div>

          {propertiesError && (
            <div role="alert" className="flex flex-wrap items-center justify-between gap-3 p-4 text-red-700 bg-red-50 rounded-lg">
              <span>{propertiesError}</span>
              <button
                type="button"
                onClick={() => setRefreshAttempt((attempt) => attempt + 1)}
                className="text-sm font-semibold underline underline-offset-2 focus:outline-none focus:ring-2 focus:ring-red-500 rounded"
              >
                Retry
              </button>
            </div>
          )}

          {!propertiesLoading && !propertiesError && !properties.length && (
            <div className="p-6 text-sm text-gray-600 bg-gray-50 rounded-lg">
              No properties are available for this account.
            </div>
          )}

          {selectedProperty && !propertiesError && (
            <div className="space-y-6">
              <RevenueSummary
                propertyId={selectedProperty}
                period={period}
                periodLabel={periodLabel}
                authScope={authScope}
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
