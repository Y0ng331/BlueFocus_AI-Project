import redis
import os, sys 
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from conf import cnf 


pool = redis.ConnectionPool(host=cnf.redis['host'], port=cnf.redis['port'], db=cnf.redis['db'], password=cnf.redis['pawd'] if cnf.redis['pawd'] else None)
redis_client = redis.Redis(connection_pool=pool)