package gov.noaa.pmel.sdig.client.panels;

import gov.noaa.pmel.sdig.shared.bean.Variable;

public class RequiredVarPanel extends GenericVariablePanel implements GetsDirty<Variable> {


    public RequiredVarPanel(String standardName) {

    }
    @Override
    public boolean isDirty(Variable original) {
        return hasContent() && ! getGenericVariable().equals(original);
    }
}
