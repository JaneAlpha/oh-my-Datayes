from base_data import BaseData
import numpy as np

class Factor(BaseData):
    def __init__(self):
        BaseData.__init__(self)
        # 必须加载close
        self.close = self.get_daily_data('close') # 日线数据,shape=(t*n)

        self.alpha_matrix = [0 for i in range(len(self.close))]


    def gen_alpha(self,di):
        close = self.close[:di,:]

        self.alpha = close[-1]-close[-20] # 20日动量

        self.alpha_matrix[di] = self.alpha