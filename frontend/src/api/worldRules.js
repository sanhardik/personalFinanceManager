import api from './client';

export const fetchWorldDefinitions = () =>
  api.get('/world-rules/definitions').then(r => r.data);

export const fetchWorldPortfolio = (asOfYear) =>
  api.get('/world-rules/portfolio', { params: asOfYear ? { as_of_year: asOfYear } : {} })
    .then(r => r.data);

export const fetchWorldCountries = (asOfYear) =>
  api.get('/world-rules/countries', { params: asOfYear ? { as_of_year: asOfYear } : {} })
    .then(r => r.data);

// Fetching 10 indicators from the World Bank can take a while.
export const refreshMacro = () =>
  api.post('/world-rules/macro/refresh', {}, { timeout: 180000 }).then(r => r.data);
