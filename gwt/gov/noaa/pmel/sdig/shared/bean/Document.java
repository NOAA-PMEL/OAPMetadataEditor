package gov.noaa.pmel.sdig.shared.bean;

import gov.noaa.pmel.sdig.shared.HasContent;
import gov.noaa.pmel.sdig.shared.Stringy;
import lombok.Data;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Created by rhs on 4/11/17.
 */
public class Document extends DbItem implements HasContent {

    public static final String TYPE_SOCAT = "socat";
    public static final String TYPE_OADS = "oads";

    public static enum DOC_SOURCES {
        OME_XML,
        OME_XML_ME,
        OCADS_XML,
        OCADS_XML_ME,
        OADS_XML,
        OADS_XML_ME,
        SPREADSHEET
    }

    public String getDocType() {
        return docType;
    }

    public void setDocType(String docType) {
        this.docType = docType;
    }

    private String docType = TYPE_OADS;
    private Long id;
    public Long getDbId() { return id; }
    public void setDbId(Long id) { this.id = id; }
    private Long dbVersion;
    public Long getDbVersion() { return dbVersion; }
    public void setDbVersion(Long dbVersion) { this.dbVersion = dbVersion; }
    private String source;
    public String getSource() { return source; }
    public void setSource(String source) { this.source = source; }

    String datasetIdentifier;
    public String getDatasetIdentifier() { return datasetIdentifier; }
    public void setDatasetIdentifier(String datasetIdentifier) { this.datasetIdentifier = datasetIdentifier; }

//    String datasetId;
    List<Platform> platforms;
    List<Person> investigators;
    List<Variable> variables;
    List<Variable> co2vars;
    Person dataSubmitter;
    Citation citation;
    TimeAndLocation timeAndLocation;
    List<Funding> funding;
    Variable dic;
    Variable ta;
    Variable ph;
    Variable pco2a;  // NOTE that this is overloaded as the xCO2 for SOCAT
    Variable pco2d;

    Variable sst;
    Variable ssp;
    Variable sal;

    static List<? extends Stringy> getArrayCopy(List<? extends Stringy> list) {
        ArrayList<Stringy> newList = new ArrayList<>();
        if ( list != null ) {
            for (Stringy o : list) {
                newList.add(o.sClone());
            }
        }
        return newList;
    }
    private static Stringy copyOf(Stringy obj) {
        return obj != null ? obj.sClone() : null;
    }

    public static Document copy(Document doc) {
        Document copyDoc = new Document();
//        copyDoc.id = doc.id;
        copyDoc.datasetIdentifier = doc.datasetIdentifier;
        copyDoc.docType = doc.docType;
        copyDoc.setCitation((Citation)copyOf(doc.getCitation()));
        copyDoc.setDataSubmitter((Person)copyOf(doc.getDataSubmitter()));
        copyDoc.setInvestigators((List<Person>) getArrayCopy(doc.getInvestigators()));
        copyDoc.setFunding((List<Funding>) getArrayCopy(doc.getFunding()));
        copyDoc.setPlatforms((List<Platform>) getArrayCopy(doc.getPlatforms()));
        copyDoc.setDic((Variable)copyOf(doc.getDic()));
        copyDoc.setPco2a((Variable)copyOf(doc.getPco2a()));
        copyDoc.setPco2d((Variable)copyOf(doc.getPco2d()));
        copyDoc.setPh((Variable)copyOf(doc.getPh()));
        copyDoc.setTa((Variable)copyOf(doc.getTa()));
        copyDoc.setSst((Variable)copyOf(doc.getSst()));
        copyDoc.setSsp((Variable)copyOf(doc.getSsp()));
        copyDoc.setSal((Variable)copyOf(doc.getSal()));
        copyDoc.setTimeAndLocation((TimeAndLocation) copyOf(doc.getTimeAndLocation()));
        copyDoc.setVariables((List<Variable>) getArrayCopy(doc.getVariables()));
        copyDoc.setCo2vars((List<Variable>) getArrayCopy(doc.getCo2vars()));
        return copyDoc;
    }
    public static Document EmptyDocument() {
       Document empty = new Document();
//       empty.setCitation(new Citation());
//       empty.setDataSubmitter(new Person());
//       empty.setDic(new Variable());
       empty.setFunding(Arrays.asList(new Funding[0]));
       empty.setInvestigators(Arrays.asList(new Person[0]));
//       empty.setPco2a(new Variable());
//       empty.setPco2d(new Variable());
//       empty.setPh(new Variable());
       empty.setPlatforms(Arrays.asList(new Platform[0]));
//       empty.setTa(new Variable());
//       empty.setTimeAndLocation(new TimeAndLocation());
       empty.setVariables(Arrays.asList(new Variable[0]));
        empty.setCo2vars(Arrays.asList(new Variable[0]));
       return empty;
    }

    private boolean hasContent(HasContent field) {
        return field != null && field.hasContent();
    }
    private boolean hasContent(List<? extends HasContent> list) {
        if ( list == null || list.isEmpty()) { return false; }
        for (HasContent item : list ) {
            if ( hasContent(item)) {
                return true;
            }
        }
        return false;
    }
    public boolean hasContent() {
        boolean hasContent =
                    hasContent(platforms) ||
                    hasContent(investigators) ||
                    hasContent(variables) ||
                    hasContent(co2vars) ||
                    hasContent(dataSubmitter) ||
                    hasContent(citation) ||
                    hasContent(timeAndLocation) ||
                    hasContent(funding) ||
                    hasContent(dic) ||
                    hasContent(ta) ||
                    hasContent(ph) ||
                    hasContent(pco2a) ||
                    hasContent(pco2d);
        return hasContent;
    }

    public List<Platform> getPlatforms() {
        return platforms;
    }

    public void setPlatforms(List<Platform> platforms) {
        this.platforms = platforms;
    }

    public List<Person> getInvestigators() {
        return investigators;
    }

    public void setInvestigators(List<Person> investigators) {
        this.investigators = investigators;
    }

    public List<Variable> getVariables() {
        return variables;
    }

    public void setVariables(List<Variable> variables) {
        this.variables = variables;
    }

    public List<Variable> getCo2vars() {
        return co2vars;
    }
    public void setCo2vars(List<Variable> variables) {
        this.co2vars = variables;
    }

    public List<Funding> getFunding() {
        return funding;
    }

    public void setFunding(List<Funding> funding) {
        this.funding = funding;
    }

    public Person getDataSubmitter() {
        return dataSubmitter;
    }

    public void setDataSubmitter(Person dataSubmitter) {
        this.dataSubmitter = dataSubmitter;
    }

    public Citation getCitation() {
        return citation;
    }

    public void setCitation(Citation citation) {
        this.citation = citation;
    }

    public TimeAndLocation getTimeAndLocation() {
        return timeAndLocation;
    }

    public void setTimeAndLocation(TimeAndLocation timeAndLocation) {
        this.timeAndLocation = timeAndLocation;
    }

    public Variable getDic() {
        return dic;
    }

    public void setDic(Variable dic) {
        this.dic = dic;
    }

    public Variable getTa() {
        return ta;
    }

    public void setTa(Variable ta) {
        this.ta = ta;
    }

    public Variable getPh() {
        return ph;
    }

    public void setPh(Variable ph) {
        this.ph = ph;
    }

    public Variable getPco2a() { // NOTE that this is overloaded as the xCO2 for SOCAT
        return pco2a;
    }

    public void setPco2a(Variable pco2a) {
        this.pco2a = pco2a;
    }

    public Variable getPco2d() {
        return pco2d;
    }

    public void setPco2d(Variable pco2d) { this.pco2d = pco2d; }

    public Variable getSst() { return sst; }

    public void setSst(Variable sst) { this.sst = sst; }

    public Variable getSsp() { return ssp; }

    public void setSsp(Variable ssp) { this.ssp = ssp; }

    public Variable getSal() { return sal; }

    public void setSal(Variable sal) { this.sal = sal; }

}
