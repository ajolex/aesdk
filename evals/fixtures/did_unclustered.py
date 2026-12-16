import pandas as pd
import statsmodels.formula.api as smf

df = pd.read_csv("training_policy_panel.csv")
model = smf.ols("employment_rate ~ policy_active + median_income + unemployment_rate + C(state) + C(year)", data=df)
fit = model.fit()
print(fit.summary())
