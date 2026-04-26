import urllib.request, json

base = 'http://localhost:8000'

def get(path):
    r = urllib.request.urlopen(base + path)
    return json.loads(r.read())

route = get('/route')
print('ROUTE:', route['from'], '->', route['to'])
print('  distance:', route['total_distance_m'], 'm')
print('  eta:', route['total_eta_sec'], 's')
assert route['total_distance_m'] > 0

corr = get('/corridor')
print('CORRIDOR junctions:', len(corr['junctions']))
for j in corr['junctions']:
    print(' ', j['id'], j['name'], 'ETA=' + str(j['eta_sec']) + 's', 'green=' + str(j['green_start']) + '..' + str(j['green_end']))
assert len(corr['junctions']) == 5

comp = get('/comparison')
print('COMPARISON baseline:', comp['baseline_time_sec'], 's  smart:', comp['smart_time_sec'], 's')
print('  saved:', comp['time_saved_sec'], 's   improvement:', comp['improvement_pct'], '%')
assert comp['improvement_pct'] > 0

print()
print('ALL ENDPOINT CHECKS PASS')
